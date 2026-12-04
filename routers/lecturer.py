import csv
import io
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from fastapi.responses import StreamingResponse
from sqlalchemy import and_, or_
from sqlalchemy.orm import Session

import models
import schemas
from database import get_db
from dependencies import require_roles

router = APIRouter(prefix="/api", tags=["Lecturer & TA"])


def _get_lecturer_profile(db: Session, user_id: int) -> models.Lecturer:
    lecturer = db.query(models.Lecturer).filter_by(user_id=user_id).first()
    if not lecturer:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="ملف المحاضر غير موجود لهذا الحساب",
        )
    return lecturer


def _ensure_lecturer_access(db: Session, current_user: models.User, target_lecturer_id: int) -> None:
    """الدكتور يشوف بياناته هو بس، والأدمن يشوف الكل (بند 14)"""
    if current_user.role == "lecturer":
        lecturer = _get_lecturer_profile(db, current_user.id)
        if lecturer.id != target_lecturer_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="ليس لديك صلاحية للوصول لبيانات دكتور آخر",
            )


def _ensure_session_access(
    db: Session,
    current_user: models.User,
    session: models.LectureSession,
    require_start_permission: bool = False,
) -> None:
    """حماية السيشن والتقارير حسب دور المستخدم من الـ Token فقط (بند 13 و 14 و 16)"""
    if current_user.role == "admin":
        return

    if current_user.role == "lecturer":
        lecturer = _get_lecturer_profile(db, current_user.id)
        if session.lecturer_id != lecturer.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="ليس لديك صلاحية للوصول لجلسة دكتور آخر",
            )
        return

    if current_user.role == "ta":
        assignment = (
            db.query(models.TAAssignment)
            .filter_by(
                ta_id=current_user.id,
                course_id=session.course_id,
                doctor_id=session.lecturer_id,
            )
            .first()
        )
        if not assignment:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="هذه الجلسة خارج المقررات المعيّنة لك كمعيد",
            )
        if require_start_permission and not assignment.can_start_sessions:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="ليس لديك صلاحية إدارة (بدء أو إنهاء) جلسات هذا المقرر",
            )
        return

    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="ليس لديك صلاحية للوصول لهذه الجلسة",
    )


@router.get("/lecturers/{lecturer_id}/courses")
def get_lecturer_courses(
    lecturer_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles("lecturer", "admin")),
):
    _ensure_lecturer_access(db, current_user, lecturer_id)
    if not db.query(models.Lecturer).filter_by(id=lecturer_id).first():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="الدكتور غير موجود")

    return (
        db.query(models.Course)
        .join(models.LecturerCourse, models.Course.id == models.LecturerCourse.course_id)
        .filter(models.LecturerCourse.lecturer_id == lecturer_id)
        .all()
    )


@router.get("/ta/courses")
def get_my_ta_courses(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles("ta")),
):
    """عرض المقررات المعيّنة للمعيد الحالي مع اسم الدكتور وصلاحية بدء الجلسات (بند 6 و 14)"""
    rows = (
        db.query(
            models.TAAssignment,
            models.Course,
            models.User.full_name.label("doctor_name"),
        )
        .join(models.Course, models.TAAssignment.course_id == models.Course.id)
        .join(models.Lecturer, models.TAAssignment.doctor_id == models.Lecturer.id)
        .join(models.User, models.Lecturer.user_id == models.User.id)
        .filter(models.TAAssignment.ta_id == current_user.id)
        .all()
    )
    return [
        {
            "course_id": course.id,
            "course_code": course.course_code,
            "course_name": course.course_name,
            "doctor_id": assign.doctor_id,
            "doctor_name": doctor_name,
            "can_start_sessions": bool(assign.can_start_sessions),
        }
        for assign, course, doctor_name in rows
    ]


@router.get("/sessions")
def list_sessions(
    response: Response,
    course_id: Optional[int] = Query(default=None, description="فلترة بمقرر معين"),
    status_filter: Optional[str] = Query(default=None, alias="status", description="open أو closed"),
    limit: Optional[int] = Query(default=None, ge=1, le=500, description="عدد الجلسات في الصفحة"),
    offset: int = Query(default=0, ge=0, description="تخطي عدد من الجلسات"),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles("lecturer", "ta", "admin")),
):
    """عرض الجلسات مع اسم الدكتور وفلترة الصلاحيات من السيرفر والـ Pagination (بنود 14 و 19 و 20)"""
    query = (
        db.query(
            models.LectureSession,
            models.Course,
            models.Device,
            models.User.full_name.label("lecturer_name"),
        )
        .outerjoin(models.Course, models.LectureSession.course_id == models.Course.id)
        .outerjoin(models.Device, models.LectureSession.device_id == models.Device.id)
        .outerjoin(models.Lecturer, models.LectureSession.lecturer_id == models.Lecturer.id)
        .outerjoin(models.User, models.Lecturer.user_id == models.User.id)
    )

    if current_user.role == "lecturer":
        lecturer = db.query(models.Lecturer).filter_by(user_id=current_user.id).first()
        if not lecturer:
            response.headers["X-Total-Count"] = "0"
            return []
        query = query.filter(models.LectureSession.lecturer_id == lecturer.id)

    elif current_user.role == "ta":
        assignments = db.query(models.TAAssignment).filter_by(ta_id=current_user.id).all()
        if not assignments:
            response.headers["X-Total-Count"] = "0"
            return []
        ta_filters = [
            and_(
                models.LectureSession.course_id == a.course_id,
                models.LectureSession.lecturer_id == a.doctor_id,
            )
            for a in assignments
        ]
        query = query.filter(or_(*ta_filters))

    if course_id is not None:
        query = query.filter(models.LectureSession.course_id == course_id)
    if status_filter is not None:
        query = query.filter(models.LectureSession.status == status_filter)

    total = query.count()
    response.headers["X-Total-Count"] = str(total)

    query = query.order_by(models.LectureSession.start_time.desc())
    if offset:
        query = query.offset(offset)
    if limit is not None:
        query = query.limit(limit)

    rows = query.all()
    return [
        {
            "session_id": s.id,
            "course_id": s.course_id,
            "course_code": course.course_code if course else None,
            "course_name": course.course_name if course else None,
            "lecturer_id": s.lecturer_id,
            "lecturer_name": lecturer_name,
            "device_id": s.device_id,
            "device_code": device.device_code if device else None,
            "device_location": device.location if device else None,
            "start_time": s.start_time,
            "end_time": s.end_time,
            "status": s.status,
        }
        for s, course, device, lecturer_name in rows
    ]


@router.post("/sessions/start")
def start_session(
    data: schemas.StartSessionRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles("lecturer", "ta", "admin")),
):
    """بدء محاضرة: الدكتور يتاخد من الـ Token مباشرة ويتجاهل أي lecturer_id من العميل (بند 17)"""
    course = db.query(models.Course).filter_by(id=data.course_id).first()
    if not course:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="المقرر غير موجود")

    device = db.query(models.Device).filter_by(id=data.device_id).first()
    if not device:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="الجهاز غير موجود")
    if not device.is_active:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="هذا الجهاز غير مفعّل حالياً")

    if current_user.role == "lecturer":
        # تجاهل data.lecturer_id تماماً وأخذ هوية الدكتور من الـ Token (بند 17)
        lecturer = _get_lecturer_profile(db, current_user.id)
        target_lecturer_id = lecturer.id

        assigned = (
            db.query(models.LecturerCourse)
            .filter_by(lecturer_id=target_lecturer_id, course_id=data.course_id)
            .first()
        )
        if not assigned:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="أنت غير معيّن لتدريس هذا المقرر",
            )

    elif current_user.role == "ta":
        ta_query = db.query(models.TAAssignment).filter_by(
            ta_id=current_user.id,
            course_id=data.course_id,
        )
        if data.lecturer_id is not None:
            ta_query = ta_query.filter_by(doctor_id=data.lecturer_id)

        assignments = ta_query.all()
        if not assignments:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="هذا المقرر غير معيّن لك كمعيد",
            )

        allowed = [a for a in assignments if a.can_start_sessions]
        if not allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="ليس لديك صلاحية بدء محاضرات لهذا المقرر",
            )
        if len(allowed) > 1:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="يرجى تحديد الدكتور لأنك معيّن لأكثر من دكتور في هذا المقرر",
            )
        target_lecturer_id = allowed[0].doctor_id

    else:
        # الأدمن لازم يحدد الدكتور اللي هتتفتح المحاضرة باسمه
        if data.lecturer_id is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="يجب تحديد lecturer_id عند بدء الجلسة من حساب الأدمن",
            )
        lecturer = db.query(models.Lecturer).filter_by(id=data.lecturer_id).first()
        if not lecturer:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="الدكتور غير موجود")

        assigned = (
            db.query(models.LecturerCourse)
            .filter_by(lecturer_id=lecturer.id, course_id=data.course_id)
            .first()
        )
        if not assigned:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="هذا الدكتور غير معيّن لتدريس هذا المقرر",
            )
        target_lecturer_id = lecturer.id

    open_session = (
        db.query(models.LectureSession)
        .filter_by(device_id=data.device_id, status="open")
        .first()
    )
    if open_session:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="يوجد بالفعل جلسة مفتوحة على هذا الجهاز",
        )

    new_session = models.LectureSession(
        course_id=data.course_id,
        lecturer_id=target_lecturer_id,
        device_id=data.device_id,
        start_time=datetime.now(),
        status="open",
        late_after_minutes=data.late_after_minutes,
        min_checkout_minutes=data.min_checkout_minutes,
    )
    db.add(new_session)
    db.commit()
    db.refresh(new_session)

    lecturer_obj = db.query(models.Lecturer).filter_by(id=target_lecturer_id).first()
    lecturer_user = (
        db.query(models.User).filter_by(id=lecturer_obj.user_id).first()
        if lecturer_obj
        else None
    )

    return {
        "message": "تم بدء الجلسة بنجاح",
        "session_id": new_session.id,
        "session": {
            "id": new_session.id,
            "course_id": new_session.course_id,
            "course_name": course.course_name,
            "lecturer_id": new_session.lecturer_id,
            "lecturer_name": lecturer_user.full_name if lecturer_user else None,
            "device_id": new_session.device_id,
            "start_time": new_session.start_time,
            "status": new_session.status,
            "late_after_minutes": new_session.late_after_minutes,
            "min_checkout_minutes": new_session.min_checkout_minutes,
        },
    }


@router.post("/sessions/{session_id}/end")
def end_session(
    session_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles("lecturer", "ta", "admin")),
):
    session = db.query(models.LectureSession).filter_by(id=session_id).first()
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="الجلسة غير موجودة")

    _ensure_session_access(db, current_user, session, require_start_permission=True)

    if session.status == "closed":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="الجلسة مغلقة بالفعل")

    session.status = "closed"
    session.end_time = datetime.now()

    enrolled_student_ids = [
        row.student_id
        for row in db.query(models.CourseEnrollment.student_id)
        .filter_by(course_id=session.course_id)
        .all()
    ]
    existing_student_ids = {
        row.student_id
        for row in db.query(models.AttendanceRecord.student_id)
        .filter_by(session_id=session.id)
        .all()
    }

    for student_id in enrolled_student_ids:
        if student_id not in existing_student_ids:
            db.add(
                models.AttendanceRecord(
                    session_id=session.id,
                    student_id=student_id,
                    status="absent",
                )
            )

    db.commit()
    return {"message": "تم إنهاء الجلسة بنجاح", "session_id": session.id, "end_time": session.end_time}


@router.get("/sessions/{session_id}/report")
def get_session_report(
    session_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles("lecturer", "ta", "admin")),
):
    session = db.query(models.LectureSession).filter_by(id=session_id).first()
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="الجلسة غير موجودة")

    _ensure_session_access(db, current_user, session)

    course = db.query(models.Course).filter_by(id=session.course_id).first()
    lecturer_name = (
        db.query(models.User.full_name)
        .join(models.Lecturer, models.Lecturer.user_id == models.User.id)
        .filter(models.Lecturer.id == session.lecturer_id)
        .scalar()
    )

    enrolled_rows = (
        db.query(models.Student, models.User.full_name)
        .join(models.CourseEnrollment, models.CourseEnrollment.student_id == models.Student.id)
        .join(models.User, models.Student.user_id == models.User.id)
        .filter(models.CourseEnrollment.course_id == session.course_id)
        .order_by(models.Student.student_code.asc())
        .all()
    )
    records = db.query(models.AttendanceRecord).filter_by(session_id=session.id).all()
    records_by_student = {r.student_id: r for r in records}

    students_report = []
    counts = {"present": 0, "late": 0, "incomplete": 0, "absent": 0}

    for student, full_name in enrolled_rows:
        rec = records_by_student.get(student.id)
        rec_status = rec.status if rec else "absent"
        counts[rec_status] = counts.get(rec_status, 0) + 1

        students_report.append({
            "student_id": student.id,
            "student_code": student.student_code,
            "full_name": full_name,
            "check_in_time": rec.check_in_time if rec else None,
            "check_out_time": rec.check_out_time if rec else None,
            "is_late": rec.is_late if rec else False,
            "status": rec_status,
        })

    return {
        "session_id": session.id,
        "course_id": session.course_id,
        "course_code": course.course_code if course else None,
        "course_name": course.course_name if course else None,
        "lecturer_id": session.lecturer_id,
        "lecturer_name": lecturer_name,
        "status": session.status,
        "start_time": session.start_time,
        "end_time": session.end_time,
        "summary": {"total_enrolled": len(enrolled_rows), **counts},
        "students": students_report,
    }


@router.patch("/sessions/{session_id}/attendance/{student_id}")
def update_student_attendance(
    session_id: int,
    student_id: int,
    data: schemas.ManualAttendanceUpdateRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles("lecturer", "ta", "admin")),
):
    """تعديل حضور طالب يدوياً مع تسجيل مين عدّل وإمتى في AuditLog (بند 24)"""
    session = db.query(models.LectureSession).filter_by(id=session_id).first()
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="الجلسة غير موجودة")

    _ensure_session_access(db, current_user, session)

    student = db.query(models.Student).filter_by(id=student_id).first()
    if not student:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="الطالب غير موجود")

    enrolled = (
        db.query(models.CourseEnrollment)
        .filter_by(student_id=student.id, course_id=session.course_id)
        .first()
    )
    if not enrolled:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="الطالب غير مسجل في مقرر هذه الجلسة",
        )

    record = (
        db.query(models.AttendanceRecord)
        .filter_by(session_id=session.id, student_id=student.id)
        .first()
    )

    if not record:
        record = models.AttendanceRecord(
            session_id=session.id,
            student_id=student.id,
            status=data.status,
            is_late=(data.status == "late"),
        )
        db.add(record)
        db.flush()
        action = "create"
        old_value = None
    else:
        action = "update"
        old_value = record.status
        record.status = data.status
        record.is_late = data.status == "late"

    audit = models.AuditLog(
        entity_type="attendance",
        entity_id=record.id,
        action=action,
        changed_by_user_id=current_user.id,
        old_value=old_value,
        new_value=data.status,
        note=data.note,
    )
    db.add(audit)
    db.commit()
    db.refresh(audit)

    return {
        "message": "تم تحديث حالة الحضور وتسجيل التعديل",
        "session_id": session.id,
        "student_id": student.id,
        "old_status": old_value,
        "status": record.status,
        "changed_by": current_user.full_name,
        "changed_at": audit.created_at,
        "audit_log_id": audit.id,
    }


@router.get("/sessions/{session_id}/report/csv")
def download_session_report_csv(
    session_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles("lecturer", "ta", "admin")),
):
    report = get_session_report(session_id, db, current_user)

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Student Code", "Full Name", "Check In", "Check Out", "Is Late", "Status"])

    for s in report["students"]:
        writer.writerow([
            s["student_code"],
            s["full_name"],
            s["check_in_time"] or "",
            s["check_out_time"] or "",
            "Yes" if s["is_late"] else "No",
            s["status"],
        ])

    csv_bytes = output.getvalue().encode("utf-8-sig")
    return StreamingResponse(
        io.BytesIO(csv_bytes),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename=session_{session_id}_report.csv"},
    )


if __name__ == "__main__":
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    engine = create_engine("sqlite:///:memory:")
    models.Base.metadata.create_all(bind=engine)
    db = sessionmaker(bind=engine)()

    # تجهيز بيانات وهمية في الرام
    u_admin = models.User(full_name="أدمن", email="admin@t.com", password="x", role="admin")
    u_doc1 = models.User(full_name="د. أحمد", email="d1@t.com", password="x", role="lecturer")
    u_doc2 = models.User(full_name="د. محمود", email="d2@t.com", password="x", role="lecturer")
    u_ta_can = models.User(full_name="م. كريم", email="ta1@t.com", password="x", role="ta")
    u_ta_ro = models.User(full_name="م. سارة", email="ta2@t.com", password="x", role="ta")
    u_st1 = models.User(full_name="جمال ناصر", email="s1@t.com", password="x", role="student")
    db.add_all([u_admin, u_doc1, u_doc2, u_ta_can, u_ta_ro, u_st1])
    db.commit()

    doc1 = models.Lecturer(user_id=u_doc1.id)
    doc2 = models.Lecturer(user_id=u_doc2.id)
    st1 = models.Student(user_id=u_st1.id, student_code="S1", rfid_uid="C1")
    c1 = models.Course(course_code="CS101", course_name="Java")
    c2 = models.Course(course_code="CS202", course_name="Networks")
    dev1 = models.Device(device_code="ESP-1", location="Hall 1", api_key="K1", is_active=True)
    dev2 = models.Device(device_code="ESP-2", location="Hall 2", api_key="K2", is_active=True)
    db.add_all([doc1, doc2, st1, c1, c2, dev1, dev2])
    db.commit()

    db.add_all([
        models.LecturerCourse(lecturer_id=doc1.id, course_id=c1.id),
        models.LecturerCourse(lecturer_id=doc2.id, course_id=c2.id),
        models.CourseEnrollment(student_id=st1.id, course_id=c1.id),
        models.TAAssignment(ta_id=u_ta_can.id, course_id=c1.id, doctor_id=doc1.id, can_start_sessions=True),
        models.TAAssignment(ta_id=u_ta_ro.id, course_id=c1.id, doctor_id=doc1.id, can_start_sessions=False),
    ])
    db.commit()

    # 1. دكتور 1 يفتح محاضرة ويبعت lecturer_id مزوّر بتاع دكتور 2 -> السيرفر يتجاهله ويسجلها باسم دكتور 1 (بند 17)
    started = start_session(
        schemas.StartSessionRequest(course_id=c1.id, device_id=dev1.id, lecturer_id=doc2.id),
        db=db,
        current_user=u_doc1,
    )
    sess1_id = started["session_id"]
    assert started["session"]["lecturer_id"] == doc1.id
    assert started["session"]["lecturer_name"] == "د. أحمد"

    # 2. دكتور 2 يفتح محاضرته على جهاز تاني
    started2 = start_session(
        schemas.StartSessionRequest(course_id=c2.id, device_id=dev2.id),
        db=db,
        current_user=u_doc2,
    )
    sess2_id = started2["session_id"]

    # 3. /api/sessions: دكتور 1 يشوف جلسته بس + اسم الدكتور ظاهر + X-Total-Count (بنود 14 و 19 و 20)
    resp_doc1 = Response()
    doc1_sessions = list_sessions(resp_doc1, None, None, None, 0, db, u_doc1)
    assert len(doc1_sessions) == 1 and doc1_sessions[0]["lecturer_name"] == "د. أحمد"
    assert resp_doc1.headers["X-Total-Count"] == "1"

    # أدمن يشوف الكل مع Pagination
    resp_admin = Response()
    admin_page = list_sessions(resp_admin, None, None, 1, 0, db, u_admin)
    assert len(admin_page) == 1 and resp_admin.headers["X-Total-Count"] == "2"

    # 4. دكتور 2 يحاول يفتح تقرير جلسة دكتور 1 -> 403 (بند 16)
    try:
        get_session_report(sess1_id, db, u_doc2)
        assert False
    except HTTPException as e:
        assert e.status_code == 403

    # 5. معيد بدون صلاحية بدء جلسات -> يقدر يشوف التقرير، لكن يترفض في الإنهاء أو البدء (بند 6 و 14)
    ta_courses = get_my_ta_courses(db, u_ta_ro)
    assert len(ta_courses) == 1 and ta_courses[0]["doctor_name"] == "د. أحمد"
    ta_rep = get_session_report(sess1_id, db, u_ta_ro)
    assert ta_rep["lecturer_name"] == "د. أحمد"
    try:
        end_session(sess1_id, db, u_ta_ro)
        assert False
    except HTTPException as e:
        assert e.status_code == 403

    # 6. معيد بصلاحية can_start_sessions=True يقدر ينهي الجلسة
    end_res = end_session(sess1_id, db, u_ta_can)
    assert end_res["session_id"] == sess1_id

    # 7. تعديل حضور يدوي يسجّل AuditLog بمين عدّل وإمتى (بند 24)
    upd = update_student_attendance(
        sess1_id,
        st1.id,
        schemas.ManualAttendanceUpdateRequest(status="present", note="عذر مقبول"),
        db=db,
        current_user=u_doc1,
    )
    assert upd["old_status"] == "absent" and upd["status"] == "present"
    log = db.query(models.AuditLog).filter_by(id=upd["audit_log_id"]).first()
    assert log is not None and log.changed_by_user_id == u_doc1.id and log.new_value == "present"

    # 8. اختبار تصدير CSV
    csv_resp = download_session_report_csv(sess1_id, db, u_doc1)
    assert csv_resp.media_type == "text/csv"

    db.close()
    print("✅ كل اختبارات routers/lecturer.py نجحت 100%!")