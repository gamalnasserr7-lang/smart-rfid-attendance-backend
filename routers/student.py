from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

import models
from database import get_db
from dependencies import require_roles

router = APIRouter(prefix="/api/students", tags=["Student"])


@router.get("/{student_id}/attendance")
def get_student_attendance(
    student_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles("student", "lecturer", "admin")),
):
    student = db.query(models.Student).filter_by(id=student_id).first()
    if not student:
        raise HTTPException(status_code=404, detail="الطالب غير موجود")

    # حماية الخصوصية: الطالب يشوف سجله هو فقط
    if current_user.role == "student" and student.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="لا يمكنك عرض سجل حضور طالب آخر")

    records = db.query(models.AttendanceRecord).filter_by(student_id=student.id).all()
    history = []
    for r in records:
        session = db.query(models.LectureSession).filter_by(id=r.session_id).first()
        course = db.query(models.Course).filter_by(id=session.course_id).first()
        history.append({
            "session_id": session.id,
            "course_code": course.course_code,
            "course_name": course.course_name,
            "session_date": session.start_time,
            "check_in_time": r.check_in_time,
            "check_out_time": r.check_out_time,
            "is_late": r.is_late,
            "status": r.status,
        })
    return {"student_id": student.id, "student_code": student.student_code, "attendance": history}