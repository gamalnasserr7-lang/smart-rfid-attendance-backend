import json
from datetime import datetime
from typing import Any, Dict

from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from database import SessionLocal, engine
from models import (
    AttendanceRecord,
    Course,
    CourseMarksScheme,
    Device,
    LectureSession,
    Lecturer,
    TAAssignment,
)

router = APIRouter(prefix="/api", tags=["Extra Dashboard Routes"])

_marks_table_ready = False


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def ensure_marks_table():
    global _marks_table_ready
    if not _marks_table_ready:
        CourseMarksScheme.__table__.create(bind=engine, checkfirst=True)
        _marks_table_ready = True


def resolve_lecturer_id(db: Session, incoming_id: int) -> int:
    """يدعم لو الفرونت بعت lecturer.id أو user.id"""
    lec = db.query(Lecturer).filter(Lecturer.id == incoming_id).first()
    if lec:
        return lec.id
    lec_by_user = db.query(Lecturer).filter(Lecturer.user_id == incoming_id).first()
    if lec_by_user:
        return lec_by_user.id
    return incoming_id


# 1. GET /api/devices
@router.get("/devices")
def list_devices(db: Session = Depends(get_db)):
    devices = db.query(Device).order_by(Device.id.asc()).all()
    return [
        {
            "id": d.id,
            "device_code": d.device_code,
            "location": d.location,
            "is_active": d.is_active,
            "last_seen": d.last_seen.isoformat() if d.last_seen else None,
        }
        for d in devices
    ]


# 2. GET /api/lecturers/{lecturer_id}/tas
@router.get("/lecturers/{lecturer_id}/tas")
def get_lecturer_tas(lecturer_id: int, db: Session = Depends(get_db)):
    real_lecturer_id = resolve_lecturer_id(db, lecturer_id)
    assignments = (
        db.query(TAAssignment)
        .options(
            joinedload(TAAssignment.ta),
            joinedload(TAAssignment.course),
        )
        .filter(TAAssignment.doctor_id == real_lecturer_id)
        .order_by(TAAssignment.id.desc())
        .all()
    )
    return [
        {
            "id": a.id,
            "assignment_id": a.id,
            "ta_id": a.ta_id,
            "ta_name": a.ta.full_name if a.ta else None,
            "full_name": a.ta.full_name if a.ta else None,
            "email": a.ta.email if a.ta else None,
            "course_id": a.course_id,
            "course_code": a.course.course_code if a.course else None,
            "course_name": a.course.course_name if a.course else None,
            "doctor_id": a.doctor_id,
            "can_start_sessions": a.can_start_sessions,
            "created_at": a.created_at.isoformat() if a.created_at else None,
        }
        for a in assignments
    ]


# 3. GET /api/lecturers/{lecturer_id}/sessions
@router.get("/lecturers/{lecturer_id}/sessions")
def get_lecturer_sessions(lecturer_id: int, db: Session = Depends(get_db)):
    real_lecturer_id = resolve_lecturer_id(db, lecturer_id)
    sessions = (
        db.query(LectureSession)
        .options(
            joinedload(LectureSession.course),
            joinedload(LectureSession.device),
            joinedload(LectureSession.lecturer).joinedload(Lecturer.user),
        )
        .filter(LectureSession.lecturer_id == real_lecturer_id)
        .order_by(LectureSession.start_time.desc())
        .all()
    )

    session_ids = [s.id for s in sessions]
    counts = {}
    if session_ids:
        rows = (
            db.query(AttendanceRecord.session_id, func.count(AttendanceRecord.id))
            .filter(AttendanceRecord.session_id.in_(session_ids))
            .group_by(AttendanceRecord.session_id)
            .all()
        )
        counts = {sid: cnt for sid, cnt in rows}

    return [
        {
            "id": s.id,
            "session_id": s.id,
            "course_id": s.course_id,
            "course_code": s.course.course_code if s.course else None,
            "course_name": s.course.course_name if s.course else None,
            "lecturer_id": s.lecturer_id,
            "lecturer_name": (
                s.lecturer.user.full_name
                if (s.lecturer and s.lecturer.user)
                else None
            ),
            "device_id": s.device_id,
            "device_code": s.device.device_code if s.device else None,
            "device_location": s.device.location if s.device else None,
            "start_time": s.start_time.isoformat() if s.start_time else None,
            "end_time": s.end_time.isoformat() if s.end_time else None,
            "status": s.status,
            "late_after_minutes": s.late_after_minutes,
            "min_checkout_minutes": s.min_checkout_minutes,
            "attendance_count": counts.get(s.id, 0),
        }
        for s in sessions
    ]


# 4. GET / PUT / DELETE /api/courses/{course_id}/marks-scheme
@router.get("/courses/{course_id}/marks-scheme")
def get_course_marks_scheme(course_id: int, db: Session = Depends(get_db)):
    ensure_marks_table()
    course = db.query(Course).filter(Course.id == course_id).first()
    if not course:
        raise HTTPException(status_code=404, detail="المادة غير موجودة")

    row = (
        db.query(CourseMarksScheme)
        .filter(CourseMarksScheme.course_id == course_id)
        .first()
    )
    if not row:
        return {
            "course_id": course_id,
            "configured": False,
            "total_marks": 10,
            "present_weight": 1.0,
            "late_weight": 0.5,
            "absent_weight": 0.0,
            "incomplete_weight": 0.0,
            "updated_at": None,
        }

    saved = json.loads(row.scheme_json) if row.scheme_json else {}
    return {
        "course_id": course_id,
        "configured": True,
        **saved,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


@router.put("/courses/{course_id}/marks-scheme")
def upsert_course_marks_scheme(
    course_id: int,
    payload: Dict[str, Any] = Body(...),
    db: Session = Depends(get_db),
):
    ensure_marks_table()
    course = db.query(Course).filter(Course.id == course_id).first()
    if not course:
        raise HTTPException(status_code=404, detail="المادة غير موجودة")

    clean_payload = {
        k: v for k, v in payload.items() if k not in ("course_id", "updated_at", "configured")
    }
    serialized = json.dumps(clean_payload, ensure_ascii=False)

    row = (
        db.query(CourseMarksScheme)
        .filter(CourseMarksScheme.course_id == course_id)
        .first()
    )
    if row:
        row.scheme_json = serialized
        row.updated_at = datetime.now()
    else:
        row = CourseMarksScheme(course_id=course_id, scheme_json=serialized)
        db.add(row)

    db.commit()
    db.refresh(row)

    return {
        "course_id": course_id,
        "configured": True,
        **clean_payload,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


@router.delete("/courses/{course_id}/marks-scheme")
def delete_course_marks_scheme(course_id: int, db: Session = Depends(get_db)):
    ensure_marks_table()
    row = (
        db.query(CourseMarksScheme)
        .filter(CourseMarksScheme.course_id == course_id)
        .first()
    )
    if row:
        db.delete(row)
        db.commit()
    return {"message": "تم حذف نظام الدرجات بنجاح", "course_id": course_id}