import csv
import io
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

import models
import schemas
from database import get_db
from dependencies import require_roles

router = APIRouter(prefix="/api", tags=["Lecturer"])


def _ensure_lecturer_access(db: Session, current_user: models.User, target_lecturer_id: int):
    """التأكد إن الدكتور بيدخل على بياناته ومحاضراته هو بس (الأدمن مسموحله الكل)"""
    if current_user.role == "lecturer":
        lecturer = db.query(models.Lecturer).filter_by(user_id=current_user.id).first()
        if not lecturer or lecturer.id != target_lecturer_id:
            raise HTTPException(status_code=403, detail="ليس لديك صلاحية للوصول لبيانات دكتور آخر")


@router.get("/lecturers/{lecturer_id}/courses")
def get_lecturer_courses(
    lecturer_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles("lecturer", "admin")),
):
    _ensure_lecturer_access(db, current_user, lecturer_id)
    if not db.query(models.Lecturer).filter_by(id=lecturer_id).first():
        raise HTTPException(status_code=404, detail="الدكتور غير موجود")

    links = db.query(models.LecturerCourse).filter_by(lecturer_id=lecturer_id).all()
    course_ids = [link.course_id for link in links]
    if not course_ids:
        return []
    return db.query(models.Course).filter(models.Course.id.in_(course_ids)).all()


@router.get("/sessions")
def list_sessions(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles("lecturer", "admin")),
):
    """عرض تاريخ الجلسات (الدكتور يشوف جلساته بس، والأدمن يشوف الكل)"""
    query = db.query(models.LectureSession)
    if current_user.role == "lecturer":
        lecturer = db.query(models.Lecturer).filter_by(user_id=current_user.id).first()
        if not lecturer:
            return []
        query = query.filter_by(lecturer_id=lecturer.id)

    sessions = query.order_by(models.LectureSession.start_time.desc()).all()
    result = []
    for s in sessions:
        course = db.query(models.Course).filter_by(id=s.course_id).first()
        device = db.query(models.Device).filter_by(id=s.device_id).first()
        result.append({
            "session_id": s.id,
            "course_code": course.course_code if course else None,
            "course_name": course.course_name if course else None,
            "device_location": device.location if device else None,
            "start_time": s.start_time,
            "end_time": s.end_time,
            "status": s.status,
        })
    return result


@router.post("/sessions/start")
def start_session(
    data: schemas.StartSessionRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles("lecturer", "admin")),
):
    _ensure_lecturer_access(db, current_user, data.lecturer_id)

    if not db.query(models.Course).filter_by(id=data.course_id).first():
        raise HTTPException(status_code=404, detail="المقرر غير موجود")
    if not db.query(models.Lecturer).filter_by(id=data.lecturer_id).first():
        raise HTTPException(status_code=404, detail="الدكتور غير موجود")
    if not db.query(models.Device).filter_by(id=data.device_id, is_active=True).first():
        raise HTTPException(status_code=404, detail="الجهاز غير موجود أو غير مفعل")

    assigned = db.query(models.LecturerCourse).filter_by(
        lecturer_id=data.lecturer_id, course_id=data.course_id
    ).first()
    if not assigned:
        raise HTTPException(status_code=403, detail="هذا الدكتور غير معيّن لتدريس هذا المقرر")

    open_session = (
        db.query(models.LectureSession)
        .filter_by(device_id=data.device_id, status="open")
        .first()
    )
    if open_session:
        raise HTTPException(status_code=400, detail="يوجد بالفعل جلسة مفتوحة على هذا الجهاز")

    new_session = models.LectureSession(
        course_id=data.course_id,
        lecturer_id=data.lecturer_id,
        device_id=data.device_id,
        start_time=datetime.now(),
        status="open",
        late_after_minutes=data.late_after_minutes,
        min_checkout_minutes=data.min_checkout_minutes,
    )
    db.add(new_session)
    db.commit()
    db.refresh(new_session)
    return {"message": "تم بدء الجلسة بنجاح", "session_id": new_session.id, "session": new_session}


@router.post("/sessions/{session_id}/end")
def end_session(
    session_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles("lecturer", "admin")),
):
    session = db.query(models.LectureSession).filter_by(id=session_id).first()
    if not session:
        raise HTTPException(status_code=404, detail="الجلسة غير موجودة")
    _ensure_lecturer_access(db, current_user, session.lecturer_id)
    if session.status == "closed":
        raise HTTPException(status_code=400, detail="الجلسة مغلقة بالفعل")

    session.status = "closed"
    session.end_time = datetime.now()

    enrollments = db.query(models.CourseEnrollment).filter_by(course_id=session.course_id).all()
    for enr in enrollments:
        rec = (
            db.query(models.AttendanceRecord)
            .filter_by(session_id=session.id, student_id=enr.student_id)
            .first()
        )
        if not rec:
            db.add(
                models.AttendanceRecord(
                    session_id=session.id,
                    student_id=enr.student_id,
                    status="absent",
                )
            )

    db.commit()
    return {"message": "تم إنهاء الجلسة بنجاح", "session_id": session.id, "end_time": session.end_time}


@router.get("/sessions/{session_id}/report")
def get_session_report(
    session_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles("lecturer", "admin")),
):
    session = db.query(models.LectureSession).filter_by(id=session_id).first()
    if not session:
        raise HTTPException(status_code=404, detail="الجلسة غير موجودة")
    _ensure_lecturer_access(db, current_user, session.lecturer_id)

    course = db.query(models.Course).filter_by(id=session.course_id).first()
    enrollments = db.query(models.CourseEnrollment).filter_by(course_id=session.course_id).all()
    records = db.query(models.AttendanceRecord).filter_by(session_id=session.id).all()
    records_by_student = {r.student_id: r for r in records}

    students_report = []
    counts = {"present": 0, "late": 0, "incomplete": 0, "absent": 0}

    for enr in enrollments:
        student = db.query(models.Student).filter_by(id=enr.student_id).first()
        user = db.query(models.User).filter_by(id=student.user_id).first()
        rec = records_by_student.get(student.id)

        status = rec.status if rec else "absent"
        counts[status] = counts.get(status, 0) + 1

        students_report.append({
            "student_id": student.id,
            "student_code": student.student_code,
            "full_name": user.full_name,
            "check_in_time": rec.check_in_time if rec else None,
            "check_out_time": rec.check_out_time if rec else None,
            "is_late": rec.is_late if rec else False,
            "status": status,
        })

    return {
        "session_id": session.id,
        "course_name": course.course_name,
        "status": session.status,
        "start_time": session.start_time,
        "end_time": session.end_time,
        "summary": {"total_enrolled": len(enrollments), **counts},
        "students": students_report,
    }


@router.get("/sessions/{session_id}/report/csv")
def download_session_report_csv(
    session_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles("lecturer", "admin")),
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