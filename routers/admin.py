from datetime import datetime, timedelta
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import models
import schemas
from database import get_db
from dependencies import require_roles
from security import hash_password

# كل الروابط جوه الملف ده محمية للأدمن فقط أوتوماتيك
router = APIRouter(
    prefix="/api/admin",
    tags=["Admin"],
    dependencies=[Depends(require_roles("admin"))],
)


@router.get("/students")
def list_students(db: Session = Depends(get_db)):
    students = db.query(models.Student).all()
    result = []
    for s in students:
        u = db.query(models.User).filter_by(id=s.user_id).first()
        result.append({
            "id": s.id,
            "full_name": u.full_name,
            "email": u.email,
            "student_code": s.student_code,
            "rfid_uid": s.rfid_uid,
        })
    return result


@router.post("/students")
def create_student(data: schemas.CreateStudentRequest, db: Session = Depends(get_db)):
    try:
        u = models.User(
            full_name=data.full_name,
            email=data.email,
            password=hash_password(data.password),
            role="student",
        )
        db.add(u)
        db.flush()
        s = models.Student(user_id=u.id, student_code=data.student_code, rfid_uid=data.rfid_uid)
        db.add(s)
        db.commit()
        return {"message": "تم إضافة الطالب بنجاح", "student_id": s.id}
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=400,
            detail="البريد الإلكتروني أو رقم الجلوس أو كارت الـ RFID مسجل بالفعل",
        )


@router.get("/lecturers")
def list_lecturers(db: Session = Depends(get_db)):
    lecturers = db.query(models.Lecturer).all()
    result = []
    for l in lecturers:
        u = db.query(models.User).filter_by(id=l.user_id).first()
        result.append({
            "id": l.id,
            "full_name": u.full_name,
            "email": u.email,
            "department": l.department,
        })
    return result


@router.post("/lecturers")
def create_lecturer(data: schemas.CreateLecturerRequest, db: Session = Depends(get_db)):
    try:
        u = models.User(
            full_name=data.full_name,
            email=data.email,
            password=hash_password(data.password),
            role="lecturer",
        )
        db.add(u)
        db.flush()
        l = models.Lecturer(user_id=u.id, department=data.department)
        db.add(l)
        db.commit()
        return {"message": "تم إضافة الدكتور بنجاح", "lecturer_id": l.id}
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=400, detail="البريد الإلكتروني مسجل بالفعل")


@router.get("/courses")
def list_courses(db: Session = Depends(get_db)):
    return db.query(models.Course).all()


@router.post("/courses")
def create_course(data: schemas.CreateCourseRequest, db: Session = Depends(get_db)):
    try:
        c = models.Course(course_code=data.course_code, course_name=data.course_name)
        db.add(c)
        db.commit()
        db.refresh(c)
        return c
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=400, detail="كود المقرر مسجل بالفعل")


@router.post("/enroll")
def enroll_student(data: schemas.EnrollStudentRequest, db: Session = Depends(get_db)):
    if not db.query(models.Student).filter_by(id=data.student_id).first():
        raise HTTPException(status_code=404, detail="الطالب غير موجود")
    if not db.query(models.Course).filter_by(id=data.course_id).first():
        raise HTTPException(status_code=404, detail="المقرر غير موجود")
    try:
        enr = models.CourseEnrollment(student_id=data.student_id, course_id=data.course_id)
        db.add(enr)
        db.commit()
        return {"message": "تم تسجيل الطالب في المقرر بنجاح"}
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=400, detail="الطالب مسجل في هذا المقرر بالفعل")


@router.post("/assign-lecturer")
def assign_lecturer(data: schemas.AssignLecturerRequest, db: Session = Depends(get_db)):
    if not db.query(models.Lecturer).filter_by(id=data.lecturer_id).first():
        raise HTTPException(status_code=404, detail="الدكتور غير موجود")
    if not db.query(models.Course).filter_by(id=data.course_id).first():
        raise HTTPException(status_code=404, detail="المقرر غير موجود")
    try:
        link = models.LecturerCourse(lecturer_id=data.lecturer_id, course_id=data.course_id)
        db.add(link)
        db.commit()
        return {"message": "تم تعيين الدكتور للمقرر بنجاح"}
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=400, detail="الدكتور معين لهذا المقرر بالفعل")


@router.get("/devices")
def list_devices(db: Session = Depends(get_db)):
    devices = db.query(models.Device).all()
    now = datetime.now()
    result = []
    for d in devices:
        is_online = bool(d.last_seen and (now - d.last_seen) <= timedelta(minutes=5))
        result.append({
            "id": d.id,
            "device_code": d.device_code,
            "location": d.location,
            "is_active": d.is_active,
            "last_seen": d.last_seen,
            "is_online": is_online,
        })
    return result


@router.post("/devices")
def create_device(data: schemas.CreateDeviceRequest, db: Session = Depends(get_db)):
    try:
        d = models.Device(
            device_code=data.device_code,
            location=data.location,
            api_key=data.api_key,
        )
        db.add(d)
        db.commit()
        db.refresh(d)
        return d
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=400, detail="كود الجهاز مسجل بالفعل")