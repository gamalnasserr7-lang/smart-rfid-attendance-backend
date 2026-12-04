from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import and_, or_
from sqlalchemy.orm import Session

import models
from database import get_db
from dependencies import require_roles

router = APIRouter(prefix="/api/students", tags=["Student"])


@router.get("/{student_id}/attendance")
def get_student_attendance(
    student_id: int,
    course_id: Optional[int] = Query(default=None, description="فلترة بمقرر معين"),
    limit: Optional[int] = Query(default=None, ge=1, le=500, description="عدد السجلات في الصفحة"),
    offset: int = Query(default=0, ge=0, description="تخطي عدد من السجلات"),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles("student", "lecturer", "ta", "admin")),
):
    # 1. التأكد إن الطالب موجود (بند 9)
    student = db.query(models.Student).filter_by(id=student_id).first()
    if not student:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="الطالب غير موجود",
        )

    # 2. الاستعلام الأساسي بـ Join واحد بدل N+1 Queries
    query = (
        db.query(
            models.AttendanceRecord,
            models.LectureSession,
            models.Course,
            models.User.full_name.label("lecturer_name"),
        )
        .join(models.LectureSession, models.AttendanceRecord.session_id == models.LectureSession.id)
        .join(models.Course, models.LectureSession.course_id == models.Course.id)
        .outerjoin(models.Lecturer, models.LectureSession.lecturer_id == models.Lecturer.id)
        .outerjoin(models.User, models.Lecturer.user_id == models.User.id)
        .filter(models.AttendanceRecord.student_id == student.id)
    )

    # 3. تطبيق صلاحيات النطاق لكل دور من الـ Token فقط (بند 13 و 14 و 16)
    if current_user.role == "student":
        if student.user_id != current_user.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="لا يمكنك عرض سجل حضور طالب آخر",
            )

    elif current_user.role == "lecturer":
        lecturer = db.query(models.Lecturer).filter_by(user_id=current_user.id).first()
        if not lecturer:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="ملف المحاضر غير موجود لهذا الحساب",
            )

        allowed_course_ids = [
            row.course_id
            for row in db.query(models.LecturerCourse.course_id)
            .filter_by(lecturer_id=lecturer.id)
            .all()
        ]
        if not allowed_course_ids:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="لا توجد مقررات معيّنة لك لعرض سجل هذا الطالب",
            )

        if course_id is not None and course_id not in allowed_course_ids:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="لا يمكنك عرض حضور مقرر غير معيّن لك",
            )

        is_enrolled_in_my_courses = (
            db.query(models.CourseEnrollment)
            .filter(
                models.CourseEnrollment.student_id == student.id,
                models.CourseEnrollment.course_id.in_(allowed_course_ids),
            )
            .first()
            is not None
        )
        if not is_enrolled_in_my_courses:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="لا يمكنك عرض سجل حضور طالب غير مسجل في مقرراتك",
            )

        # الدكتور يشوف محاضراته هو بس في مقرراته (مش محاضرات دكاترة تانيين)
        query = query.filter(
            models.LectureSession.lecturer_id == lecturer.id,
            models.LectureSession.course_id.in_(allowed_course_ids),
        )

    elif current_user.role == "ta":
        assignments = (
            db.query(models.TAAssignment)
            .filter_by(ta_id=current_user.id)
            .all()
        )
        if not assignments:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="لا توجد مقررات معيّنة لك كمعيد",
            )

        allowed_course_ids = list({a.course_id for a in assignments})
        if course_id is not None and course_id not in allowed_course_ids:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="لا يمكنك عرض حضور مقرر غير معيّن لك",
            )

        is_enrolled_in_ta_courses = (
            db.query(models.CourseEnrollment)
            .filter(
                models.CourseEnrollment.student_id == student.id,
                models.CourseEnrollment.course_id.in_(allowed_course_ids),
            )
            .first()
            is not None
        )
        if not is_enrolled_in_ta_courses:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="لا يمكنك عرض سجل حضور طالب غير مسجل في المقررات المعيّنة لك",
            )

        # المعيد يشوف فقط محاضرات (المقرر + الدكتور) المربوط بيهم
        ta_filters = [
            and_(
                models.LectureSession.course_id == a.course_id,
                models.LectureSession.lecturer_id == a.doctor_id,
            )
            for a in assignments
        ]
        query = query.filter(or_(*ta_filters))

    # 4. فلترة اختيارية بمقرر محدد + Pagination (بند 19)
    if course_id is not None:
        query = query.filter(models.LectureSession.course_id == course_id)

    total = query.count()
    query = query.order_by(models.LectureSession.start_time.desc())
    if offset:
        query = query.offset(offset)
    if limit is not None:
        query = query.limit(limit)

    rows = query.all()
    student_user = db.query(models.User).filter_by(id=student.user_id).first()

    history = [
        {
            "session_id": session.id,
            "course_id": course.id,
            "course_code": course.course_code,
            "course_name": course.course_name,
            "lecturer_name": lecturer_name,
            "session_date": session.start_time,
            "check_in_time": record.check_in_time,
            "check_out_time": record.check_out_time,
            "is_late": record.is_late,
            "status": record.status,
        }
        for record, session, course, lecturer_name in rows
    ]

    return {
        "student_id": student.id,
        "student_name": student_user.full_name if student_user else None,
        "student_code": student.student_code,
        "total": total,
        "limit": limit,
        "offset": offset,
        "attendance": history,
    }


if __name__ == "__main__":
    from datetime import datetime, timedelta
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    engine = create_engine("sqlite:///:memory:")
    models.Base.metadata.create_all(bind=engine)
    db = sessionmaker(bind=engine)()

    # تجهيز مستخدمين وبيانات وهمية في الرام
    u_admin = models.User(full_name="أدمن", email="admin@t.com", password="x", role="admin")
    u_doc1 = models.User(full_name="د. أحمد", email="d1@t.com", password="x", role="lecturer")
    u_doc2 = models.User(full_name="د. محمود", email="d2@t.com", password="x", role="lecturer")
    u_ta = models.User(full_name="م. كريم", email="ta@t.com", password="x", role="ta")
    u_st1 = models.User(full_name="جمال ناصر", email="s1@t.com", password="x", role="student")
    u_st2 = models.User(full_name="عمر خالد", email="s2@t.com", password="x", role="student")
    db.add_all([u_admin, u_doc1, u_doc2, u_ta, u_st1, u_st2])
    db.commit()

    doc1 = models.Lecturer(user_id=u_doc1.id)
    doc2 = models.Lecturer(user_id=u_doc2.id)
    st1 = models.Student(user_id=u_st1.id, student_code="S1", rfid_uid="C1")
    st2 = models.Student(user_id=u_st2.id, student_code="S2", rfid_uid="C2")
    c1 = models.Course(course_code="CS101", course_name="Java")
    c2 = models.Course(course_code="CS202", course_name="Networks")
    dev = models.Device(device_code="ESP-1", api_key="K1", is_active=True)
    db.add_all([doc1, doc2, st1, st2, c1, c2, dev])
    db.commit()

    # doc1 يدرّس c1، وdoc2 يدرّس c2، والمعيد مربوط بـ (c1, doc1) فقط
    db.add_all([
        models.LecturerCourse(lecturer_id=doc1.id, course_id=c1.id),
        models.LecturerCourse(lecturer_id=doc2.id, course_id=c2.id),
        models.TAAssignment(ta_id=u_ta.id, course_id=c1.id, doctor_id=doc1.id, can_start_sessions=False),
        # st1 مسجل في c1 و c2، بينما st2 مسجل في c2 فقط
        models.CourseEnrollment(student_id=st1.id, course_id=c1.id),
        models.CourseEnrollment(student_id=st1.id, course_id=c2.id),
        models.CourseEnrollment(student_id=st2.id, course_id=c2.id),
    ])
    t0 = datetime(2026, 12, 4, 10, 0, 0)
    s1 = models.LectureSession(course_id=c1.id, lecturer_id=doc1.id, device_id=dev.id, start_time=t0)
    s2 = models.LectureSession(course_id=c2.id, lecturer_id=doc2.id, device_id=dev.id, start_time=t0 + timedelta(hours=2))
    db.add_all([s1, s2])
    db.commit()

    db.add_all([
        models.AttendanceRecord(session_id=s1.id, student_id=st1.id, status="present"),
        models.AttendanceRecord(session_id=s2.id, student_id=st1.id, status="late"),
        models.AttendanceRecord(session_id=s2.id, student_id=st2.id, status="present"),
    ])
    db.commit()

    # 1. طالب غير موجود -> 404 (بند 9)
    try:
        get_student_attendance(999, None, None, 0, db, u_admin)
        assert False
    except HTTPException as e:
        assert e.status_code == 404

    # 2. طالب يشوف سجله هو -> يشوف المادتين
    own = get_student_attendance(st1.id, None, None, 0, db, u_st1)
    assert own["total"] == 2 and len(own["attendance"]) == 2

    # 3. طالب يحاول يشوف سجل طالب تاني -> 403 (بند 14 و 16)
    try:
        get_student_attendance(st2.id, None, None, 0, db, u_st1)
        assert False
    except HTTPException as e:
        assert e.status_code == 403

    # 4. دكتور 1 يشوف سجل طالب 1 -> يشوف مادته c1 بس وميشوفش محاضرة دكتور 2 (بند 14 و 16)
    doc1_view = get_student_attendance(st1.id, None, None, 0, db, u_doc1)
    assert doc1_view["total"] == 1
    assert doc1_view["attendance"][0]["course_code"] == "CS101"
    assert doc1_view["attendance"][0]["lecturer_name"] == "د. أحمد"

    # 5. دكتور 1 يحاول يشوف طالب 2 (مش في مواده) -> 403
    try:
        get_student_attendance(st2.id, None, None, 0, db, u_doc1)
        assert False
    except HTTPException as e:
        assert e.status_code == 403

    # 6. معيد مربوط بـ c1 يشوف سجل طالب 1 -> يشوف c1 فقط، ويترفض مع طالب 2
    ta_view = get_student_attendance(st1.id, None, None, 0, db, u_ta)
    assert ta_view["total"] == 1 and ta_view["attendance"][0]["course_code"] == "CS101"
    try:
        get_student_attendance(st2.id, None, None, 0, db, u_ta)
        assert False
    except HTTPException as e:
        assert e.status_code == 403

    # 7. أدمن يشوف الكل + اختبار Pagination (بند 19)
    admin_page = get_student_attendance(st1.id, None, 1, 0, db, u_admin)
    assert admin_page["total"] == 2 and len(admin_page["attendance"]) == 1

    db.close()
    print("✅ كل اختبارات routers/student.py نجحت 100%!")