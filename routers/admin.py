from datetime import datetime, timedelta
from typing import List, Optional, Union

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Response, status
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import models
import schemas
from database import get_db
from dependencies import require_roles
from security import hash_password

# كل الروابط جوه الملف ده محمية للأدمن فقط أوتوماتيك (بند 15: أي دكتور/معيد/طالب ياخد 403)
router = APIRouter(
    prefix="/api/admin",
    tags=["Admin"],
    dependencies=[Depends(require_roles("admin"))],
)


# ==========================================
# دوال مساعدة للفحص المسبق (409) والتنسيق الآمن
# ==========================================
def _ensure_email_unique(db: Session, email: str, exclude_user_id: Optional[int] = None) -> None:
    """التأكد إن الإيميل مش مكرر على مستوى كل الـ roles (بند 7)"""
    query = db.query(models.User).filter(func.lower(models.User.email) == email.strip().lower())
    if exclude_user_id is not None:
        query = query.filter(models.User.id != exclude_user_id)
    if query.first():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="البريد الإلكتروني مسجل بالفعل لحساب آخر",
        )


def _ensure_student_unique(
    db: Session,
    student_code: Optional[str] = None,
    rfid_uid: Optional[str] = None,
    exclude_student_id: Optional[int] = None,
) -> None:
    if student_code is not None:
        q = db.query(models.Student).filter(
            func.lower(models.Student.student_code) == student_code.strip().lower()
        )
        if exclude_student_id is not None:
            q = q.filter(models.Student.id != exclude_student_id)
        if q.first():
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="كود الطالب (student_code) مسجل بالفعل",
            )

    if rfid_uid is not None:
        q = db.query(models.Student).filter(
            func.lower(models.Student.rfid_uid) == rfid_uid.strip().lower()
        )
        if exclude_student_id is not None:
            q = q.filter(models.Student.id != exclude_student_id)
        if q.first():
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="كارت الـ RFID (rfid_uid) مسجل لطالب آخر بالفعل",
            )


def _ensure_course_unique(
    db: Session,
    course_code: str,
    exclude_course_id: Optional[int] = None,
) -> None:
    q = db.query(models.Course).filter(
        func.lower(models.Course.course_code) == course_code.strip().lower()
    )
    if exclude_course_id is not None:
        q = q.filter(models.Course.id != exclude_course_id)
    if q.first():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="كود المقرر (course_code) مسجل بالفعل",
        )


def _ensure_device_unique(
    db: Session,
    device_code: Optional[str] = None,
    api_key: Optional[str] = None,
    exclude_device_id: Optional[int] = None,
) -> None:
    if device_code is not None:
        q = db.query(models.Device).filter(
            func.lower(models.Device.device_code) == device_code.strip().lower()
        )
        if exclude_device_id is not None:
            q = q.filter(models.Device.id != exclude_device_id)
        if q.first():
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="كود الجهاز (device_code) مسجل بالفعل",
            )

    if api_key is not None:
        q = db.query(models.Device).filter(models.Device.api_key == api_key.strip())
        if exclude_device_id is not None:
            q = q.filter(models.Device.id != exclude_device_id)
        if q.first():
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="مفتاح الأمان (api_key) مستخدم لجهاز آخر بالفعل",
            )


def _serialize_device(device: models.Device, now: Optional[datetime] = None) -> dict:
    """إخراج بيانات الجهاز بدون api_key نهائياً (بند 18)"""
    current_time = now or datetime.now()
    is_online = bool(device.last_seen and (current_time - device.last_seen) <= timedelta(minutes=5))
    return {
        "id": device.id,
        "device_code": device.device_code,
        "location": device.location,
        "is_active": device.is_active,
        "last_seen": device.last_seen,
        "is_online": is_online,
    }


def _get_ta_assignments_list(db: Session, ta_id: int) -> list[dict]:
    rows = (
        db.query(
            models.TAAssignment,
            models.Course,
            models.User.full_name.label("doctor_name"),
        )
        .join(models.Course, models.TAAssignment.course_id == models.Course.id)
        .join(models.Lecturer, models.TAAssignment.doctor_id == models.Lecturer.id)
        .join(models.User, models.Lecturer.user_id == models.User.id)
        .filter(models.TAAssignment.ta_id == ta_id)
        .all()
    )
    return [
        {
            "id": assign.id,
            "course_id": assign.course_id,
            "course_code": course.course_code,
            "course_name": course.course_name,
            "doctor_id": assign.doctor_id,
            "doctor_name": doctor_name,
            "can_start_sessions": bool(assign.can_start_sessions),
        }
        for assign, course, doctor_name in rows
    ]


# ==========================================
# 1. إدارة الطلاب (Students)
# ==========================================
@router.get("/students")
def list_students(
    response: Response,
    limit: Optional[int] = Query(default=None, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    query = (
        db.query(models.Student, models.User)
        .join(models.User, models.Student.user_id == models.User.id)
        .order_by(models.Student.id.asc())
    )
    response.headers["X-Total-Count"] = str(query.count())
    if offset:
        query = query.offset(offset)
    if limit is not None:
        query = query.limit(limit)

    return [
        {
            "id": s.id,
            "user_id": u.id,
            "full_name": u.full_name,
            "email": u.email,
            "student_code": s.student_code,
            "rfid_uid": s.rfid_uid,
        }
        for s, u in query.all()
    ]


@router.post("/students", status_code=status.HTTP_201_CREATED)
def create_student(data: schemas.CreateStudentRequest, db: Session = Depends(get_db)):
    _ensure_email_unique(db, data.email)
    _ensure_student_unique(db, student_code=data.student_code, rfid_uid=data.rfid_uid)

    try:
        user = models.User(
            full_name=data.full_name,
            email=data.email,
            password=hash_password(data.password),
            role="student",
        )
        db.add(user)
        db.flush()
        student = models.Student(
            user_id=user.id,
            student_code=data.student_code,
            rfid_uid=data.rfid_uid,
        )
        db.add(student)
        db.commit()
        db.refresh(student)
        return {
            "message": "تم إضافة الطالب بنجاح",
            "id": student.id,
            "student_id": student.id,
            "full_name": user.full_name,
            "email": user.email,
            "student_code": student.student_code,
            "rfid_uid": student.rfid_uid,
        }
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="البريد الإلكتروني أو كود الطالب أو كارت الـ RFID مسجل بالفعل",
        )


@router.patch("/students/{student_id}")
def update_student(
    student_id: int,
    data: schemas.UpdateStudentRequest,
    db: Session = Depends(get_db),
):
    """تعديل جزئي لبيانات الطالب؛ الباسورد الفاضي أو غير المبعوت يتساب زي ما هو (بند 1)"""
    student = db.query(models.Student).filter_by(id=student_id).first()
    if not student:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="الطالب غير موجود")

    user = db.query(models.User).filter_by(id=student.user_id).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="حساب الطالب غير موجود")

    if data.email is not None:
        _ensure_email_unique(db, data.email, exclude_user_id=user.id)
        user.email = data.email
    if data.full_name is not None:
        user.full_name = data.full_name
    if data.password:
        user.password = hash_password(data.password)
    if data.student_code is not None:
        _ensure_student_unique(db, student_code=data.student_code, exclude_student_id=student.id)
        student.student_code = data.student_code
    if data.rfid_uid is not None:
        _ensure_student_unique(db, rfid_uid=data.rfid_uid, exclude_student_id=student.id)
        student.rfid_uid = data.rfid_uid

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="تعارض في البيانات: البريد الإلكتروني أو كود الطالب أو الكارت مستخدم بالفعل",
        )

    return {
        "message": "تم تحديث بيانات الطالب بنجاح",
        "id": student.id,
        "full_name": user.full_name,
        "email": user.email,
        "student_code": student.student_code,
        "rfid_uid": student.rfid_uid,
    }


# ==========================================
# 2. إدارة الدكاترة (Lecturers)
# ==========================================
@router.get("/lecturers")
def list_lecturers(
    response: Response,
    limit: Optional[int] = Query(default=None, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    query = (
        db.query(models.Lecturer, models.User)
        .join(models.User, models.Lecturer.user_id == models.User.id)
        .order_by(models.Lecturer.id.asc())
    )
    response.headers["X-Total-Count"] = str(query.count())
    if offset:
        query = query.offset(offset)
    if limit is not None:
        query = query.limit(limit)

    return [
        {
            "id": lec.id,
            "user_id": u.id,
            "full_name": u.full_name,
            "email": u.email,
            "department": lec.department,
        }
        for lec, u in query.all()
    ]


@router.post("/lecturers", status_code=status.HTTP_201_CREATED)
def create_lecturer(data: schemas.CreateLecturerRequest, db: Session = Depends(get_db)):
    _ensure_email_unique(db, data.email)

    try:
        user = models.User(
            full_name=data.full_name,
            email=data.email,
            password=hash_password(data.password),
            role="lecturer",
        )
        db.add(user)
        db.flush()
        lecturer = models.Lecturer(user_id=user.id, department=data.department)
        db.add(lecturer)
        db.commit()
        db.refresh(lecturer)
        return {
            "message": "تم إضافة الدكتور بنجاح",
            "id": lecturer.id,
            "lecturer_id": lecturer.id,
            "full_name": user.full_name,
            "email": user.email,
            "department": lecturer.department,
        }
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="البريد الإلكتروني مسجل بالفعل",
        )


@router.patch("/lecturers/{lecturer_id}")
def update_lecturer(
    lecturer_id: int,
    data: schemas.UpdateLecturerRequest,
    db: Session = Depends(get_db),
):
    """تعديل جزئي لبيانات الدكتور (بند 1)"""
    lecturer = db.query(models.Lecturer).filter_by(id=lecturer_id).first()
    if not lecturer:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="الدكتور غير موجود")

    user = db.query(models.User).filter_by(id=lecturer.user_id).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="حساب الدكتور غير موجود")

    if data.email is not None:
        _ensure_email_unique(db, data.email, exclude_user_id=user.id)
        user.email = data.email
    if data.full_name is not None:
        user.full_name = data.full_name
    if data.password:
        user.password = hash_password(data.password)
    if "department" in data.model_fields_set:
        lecturer.department = data.department

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="البريد الإلكتروني مسجل بالفعل",
        )

    return {
        "message": "تم تحديث بيانات الدكتور بنجاح",
        "id": lecturer.id,
        "full_name": user.full_name,
        "email": user.email,
        "department": lecturer.department,
    }


# ==========================================
# 3. إدارة المعيدين (Teaching Assistants - بند 5 و 6)
# ==========================================
@router.get("/tas")
def list_tas(
    response: Response,
    limit: Optional[int] = Query(default=None, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    query = db.query(models.User).filter_by(role="ta").order_by(models.User.id.asc())
    response.headers["X-Total-Count"] = str(query.count())
    if offset:
        query = query.offset(offset)
    if limit is not None:
        query = query.limit(limit)

    return [
        {
            "id": ta.id,
            "full_name": ta.full_name,
            "email": ta.email,
            "role": ta.role,
            "assignments": _get_ta_assignments_list(db, ta.id),
        }
        for ta in query.all()
    ]


@router.post("/tas", status_code=status.HTTP_201_CREATED)
def create_ta(data: schemas.CreateTARequest, db: Session = Depends(get_db)):
    _ensure_email_unique(db, data.email)

    try:
        ta = models.User(
            full_name=data.full_name,
            email=data.email,
            password=hash_password(data.password),
            role="ta",
        )
        db.add(ta)
        db.commit()
        db.refresh(ta)
        return {
            "message": "تم إضافة المعيد بنجاح",
            "id": ta.id,
            "ta_id": ta.id,
            "full_name": ta.full_name,
            "email": ta.email,
            "role": ta.role,
            "assignments": [],
        }
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="البريد الإلكتروني مسجل بالفعل",
        )


@router.patch("/tas/{ta_id}")
def update_ta(
    ta_id: int,
    data: schemas.UpdateTARequest,
    db: Session = Depends(get_db),
):
    ta = db.query(models.User).filter_by(id=ta_id, role="ta").first()
    if not ta:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="المعيد غير موجود")

    if data.email is not None:
        _ensure_email_unique(db, data.email, exclude_user_id=ta.id)
        ta.email = data.email
    if data.full_name is not None:
        ta.full_name = data.full_name
    if data.password:
        ta.password = hash_password(data.password)

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="البريد الإلكتروني مسجل بالفعل",
        )

    return {
        "message": "تم تحديث بيانات المعيد بنجاح",
        "id": ta.id,
        "full_name": ta.full_name,
        "email": ta.email,
        "role": ta.role,
        "assignments": _get_ta_assignments_list(db, ta.id),
    }


@router.put("/tas/{ta_id}/assignments")
def set_ta_assignments(
    ta_id: int,
    payload: Union[schemas.UpdateTAAssignmentsRequest, List[schemas.TAAssignmentItem]] = Body(...),
    db: Session = Depends(get_db),
):
    """تعيين مقررات ودكاترة المعيد (يقبل List مباشرة أو Object فيه assignments - بند 5 و 6)"""
    ta = db.query(models.User).filter_by(id=ta_id, role="ta").first()
    if not ta:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="المعيد غير موجود")

    items = (
        payload.assignments
        if isinstance(payload, schemas.UpdateTAAssignmentsRequest)
        else payload
    )

    # فحص وجود كل المقررات والدكاترة قبل الحفظ (بند 9)
    course_ids = {item.course_id for item in items}
    doctor_ids = {item.doctor_id for item in items}

    if course_ids:
        existing_courses = {
            row.id
            for row in db.query(models.Course.id).filter(models.Course.id.in_(course_ids)).all()
        }
        missing_courses = sorted(course_ids - existing_courses)
        if missing_courses:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"المقررات التالية غير موجودة: {missing_courses}",
            )

    if doctor_ids:
        existing_doctors = {
            row.id
            for row in db.query(models.Lecturer.id).filter(models.Lecturer.id.in_(doctor_ids)).all()
        }
        missing_doctors = sorted(doctor_ids - existing_doctors)
        if missing_doctors:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"الدكاترة التالون غير موجودين: {missing_doctors}",
            )

    # إزالة التكرار داخل نفس الطلب لو اتبعت نفس (course_id, doctor_id) مرتين
    deduped: dict[tuple[int, int], bool] = {}
    for item in items:
        deduped[(item.course_id, item.doctor_id)] = bool(item.can_start_sessions)

    db.query(models.TAAssignment).filter_by(ta_id=ta.id).delete(synchronize_session=False)
    for (course_id, doctor_id), can_start in deduped.items():
        db.add(
            models.TAAssignment(
                ta_id=ta.id,
                course_id=course_id,
                doctor_id=doctor_id,
                can_start_sessions=can_start,
            )
        )
    db.commit()

    return {
        "message": "تم تحديث تعيينات المعيد بنجاح",
        "ta_id": ta.id,
        "assignments": _get_ta_assignments_list(db, ta.id),
    }


# ==========================================
# 4. إدارة المقررات (Courses)
# ==========================================
@router.get("/courses")
def list_courses(
    response: Response,
    limit: Optional[int] = Query(default=None, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    query = db.query(models.Course).order_by(models.Course.id.asc())
    response.headers["X-Total-Count"] = str(query.count())
    if offset:
        query = query.offset(offset)
    if limit is not None:
        query = query.limit(limit)
    return query.all()


@router.post("/courses", status_code=status.HTTP_201_CREATED)
def create_course(data: schemas.CreateCourseRequest, db: Session = Depends(get_db)):
    _ensure_course_unique(db, data.course_code)

    try:
        course = models.Course(course_code=data.course_code, course_name=data.course_name)
        db.add(course)
        db.commit()
        db.refresh(course)
        return course
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="كود المقرر مسجل بالفعل",
        )


@router.patch("/courses/{course_id}")
def update_course(
    course_id: int,
    data: schemas.UpdateCourseRequest,
    db: Session = Depends(get_db),
):
    """تعديل جزئي للمقرر (بند 1)"""
    course = db.query(models.Course).filter_by(id=course_id).first()
    if not course:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="المقرر غير موجود")

    if data.course_code is not None:
        _ensure_course_unique(db, data.course_code, exclude_course_id=course.id)
        course.course_code = data.course_code
    if data.course_name is not None:
        course.course_name = data.course_name

    try:
        db.commit()
        db.refresh(course)
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="كود المقرر مسجل بالفعل",
        )

    return course


@router.get("/courses/{course_id}/students")
def list_course_students(
    course_id: int,
    response: Response,
    limit: Optional[int] = Query(default=None, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    """عرض الطلاب المسجلين في مقرر معين (بند 3 و 19)"""
    if not db.query(models.Course).filter_by(id=course_id).first():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="المقرر غير موجود")

    query = (
        db.query(models.CourseEnrollment, models.Student, models.User)
        .join(models.Student, models.CourseEnrollment.student_id == models.Student.id)
        .join(models.User, models.Student.user_id == models.User.id)
        .filter(models.CourseEnrollment.course_id == course_id)
        .order_by(models.Student.student_code.asc())
    )
    response.headers["X-Total-Count"] = str(query.count())
    if offset:
        query = query.offset(offset)
    if limit is not None:
        query = query.limit(limit)

    return [
        {
            "enrollment_id": enr.id,
            "id": student.id,
            "student_id": student.id,
            "full_name": user.full_name,
            "email": user.email,
            "student_code": student.student_code,
            "rfid_uid": student.rfid_uid,
        }
        for enr, student, user in query.all()
    ]


# ==========================================
# 5. تسجيل الطلاب وتعيين الدكاترة (Enroll & Assign)
# ==========================================
@router.post("/enroll", status_code=status.HTTP_201_CREATED)
def enroll_student(data: schemas.EnrollStudentRequest, db: Session = Depends(get_db)):
    if not db.query(models.Student).filter_by(id=data.student_id).first():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="الطالب غير موجود")
    if not db.query(models.Course).filter_by(id=data.course_id).first():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="المقرر غير موجود")

    existing = (
        db.query(models.CourseEnrollment)
        .filter_by(student_id=data.student_id, course_id=data.course_id)
        .first()
    )
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="الطالب مسجل في هذا المقرر بالفعل",
        )

    enrollment = models.CourseEnrollment(student_id=data.student_id, course_id=data.course_id)
    db.add(enrollment)
    db.commit()
    db.refresh(enrollment)
    return {
        "message": "تم تسجيل الطالب في المقرر بنجاح",
        "enrollment_id": enrollment.id,
    }


@router.post("/enroll/bulk")
def bulk_enroll_students(data: schemas.BulkEnrollRequest, db: Session = Depends(get_db)):
    """تسجيل مجموعة طلاب دفعة واحدة مع تقرير دقيق بالنتائج (بند 2)"""
    if not db.query(models.Course).filter_by(id=data.course_id).first():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="المقرر غير موجود")

    unique_ids = list(dict.fromkeys(data.student_ids))
    existing_students = {
        row.id
        for row in db.query(models.Student.id).filter(models.Student.id.in_(unique_ids)).all()
    }
    already_enrolled_set = {
        row.student_id
        for row in db.query(models.CourseEnrollment.student_id)
        .filter(
            models.CourseEnrollment.course_id == data.course_id,
            models.CourseEnrollment.student_id.in_(existing_students or [-1]),
        )
        .all()
    }

    added: list[int] = []
    already_enrolled: list[int] = []
    invalid_student_ids: list[int] = []

    for sid in unique_ids:
        if sid not in existing_students:
            invalid_student_ids.append(sid)
        elif sid in already_enrolled_set:
            already_enrolled.append(sid)
        else:
            db.add(models.CourseEnrollment(student_id=sid, course_id=data.course_id))
            added.append(sid)

    db.commit()
    return {
        "course_id": data.course_id,
        "added": added,
        "already_enrolled": already_enrolled,
        "invalid_student_ids": invalid_student_ids,
        "counts": {
            "added": len(added),
            "already_enrolled": len(already_enrolled),
            "invalid": len(invalid_student_ids),
        },
    }


@router.delete("/courses/{course_id}/students/{student_id}")
def remove_course_student(
    course_id: int,
    student_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles("admin")),
):
    """إزالة تسجيل طالب من مقرر مع تسجيل العملية في AuditLog (بند 4 و 24)"""
    enrollment = (
        db.query(models.CourseEnrollment)
        .filter_by(course_id=course_id, student_id=student_id)
        .first()
    )
    if not enrollment:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="تسجيل الطالب في هذا المقرر غير موجود",
        )

    enrollment_id = enrollment.id
    db.delete(enrollment)
    db.add(
        models.AuditLog(
            entity_type="enrollment",
            entity_id=enrollment_id,
            action="delete",
            changed_by_user_id=current_user.id,
            old_value=f"course_id={course_id},student_id={student_id}",
            new_value=None,
        )
    )
    db.commit()
    return {
        "message": "تم إزالة الطالب من المقرر بنجاح",
        "course_id": course_id,
        "student_id": student_id,
    }


@router.delete("/enrollments/{enrollment_id}")
def remove_enrollment_by_id(
    enrollment_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles("admin")),
):
    """إزالة تسجيل طالب باستخدام enrollment_id مباشرة (بند 4 و 24)"""
    enrollment = db.query(models.CourseEnrollment).filter_by(id=enrollment_id).first()
    if not enrollment:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="التسجيل غير موجود")

    course_id = enrollment.course_id
    student_id = enrollment.student_id
    db.delete(enrollment)
    db.add(
        models.AuditLog(
            entity_type="enrollment",
            entity_id=enrollment_id,
            action="delete",
            changed_by_user_id=current_user.id,
            old_value=f"course_id={course_id},student_id={student_id}",
            new_value=None,
        )
    )
    db.commit()
    return {
        "message": "تم حذف التسجيل بنجاح",
        "enrollment_id": enrollment_id,
        "course_id": course_id,
        "student_id": student_id,
    }


@router.post("/assign-lecturer", status_code=status.HTTP_201_CREATED)
def assign_lecturer(data: schemas.AssignLecturerRequest, db: Session = Depends(get_db)):
    if not db.query(models.Lecturer).filter_by(id=data.lecturer_id).first():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="الدكتور غير موجود")
    if not db.query(models.Course).filter_by(id=data.course_id).first():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="المقرر غير موجود")

    existing = (
        db.query(models.LecturerCourse)
        .filter_by(lecturer_id=data.lecturer_id, course_id=data.course_id)
        .first()
    )
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="الدكتور معيّن لهذا المقرر بالفعل",
        )

    link = models.LecturerCourse(lecturer_id=data.lecturer_id, course_id=data.course_id)
    db.add(link)
    db.commit()
    return {"message": "تم تعيين الدكتور للمقرر بنجاح"}


# ==========================================
# 6. إدارة أجهزة الـ ESP32 (Devices - بند 1 و 7 و 18)
# ==========================================
@router.get("/devices")
def list_devices(
    response: Response,
    limit: Optional[int] = Query(default=None, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    query = db.query(models.Device).order_by(models.Device.id.asc())
    response.headers["X-Total-Count"] = str(query.count())
    if offset:
        query = query.offset(offset)
    if limit is not None:
        query = query.limit(limit)

    now = datetime.now()
    return [_serialize_device(d, now) for d in query.all()]


@router.post("/devices", status_code=status.HTTP_201_CREATED)
def create_device(data: schemas.CreateDeviceRequest, db: Session = Depends(get_db)):
    _ensure_device_unique(db, device_code=data.device_code, api_key=data.api_key)

    try:
        device = models.Device(
            device_code=data.device_code,
            location=data.location,
            api_key=data.api_key,
        )
        db.add(device)
        db.commit()
        db.refresh(device)
        return _serialize_device(device)
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="كود الجهاز أو مفتاح الأمان مسجل بالفعل",
        )


@router.patch("/devices/{device_id}")
def update_device(
    device_id: int,
    data: schemas.UpdateDeviceRequest,
    db: Session = Depends(get_db),
):
    """تعديل جزئي للجهاز؛ لو api_key فاضي أو مش مبعوت يتساب زي ما هو (بند 1 و 18)"""
    device = db.query(models.Device).filter_by(id=device_id).first()
    if not device:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="الجهاز غير موجود")

    if data.device_code is not None:
        _ensure_device_unique(db, device_code=data.device_code, exclude_device_id=device.id)
        device.device_code = data.device_code
    if "location" in data.model_fields_set:
        device.location = data.location
    if data.is_active is not None:
        device.is_active = data.is_active
    if data.api_key:
        _ensure_device_unique(db, api_key=data.api_key, exclude_device_id=device.id)
        device.api_key = data.api_key

    try:
        db.commit()
        db.refresh(device)
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="كود الجهاز أو مفتاح الأمان مسجل بالفعل",
        )

    return _serialize_device(device)


# ==========================================
# 7. سجل التعديلات (Audit Trail - بند 24)
# ==========================================
@router.get("/audit-logs")
def list_audit_logs(
    response: Response,
    entity_type: Optional[str] = Query(default=None, description="attendance | grade | enrollment"),
    limit: Optional[int] = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    query = (
        db.query(models.AuditLog, models.User)
        .join(models.User, models.AuditLog.changed_by_user_id == models.User.id)
        .order_by(models.AuditLog.created_at.desc(), models.AuditLog.id.desc())
    )
    if entity_type:
        query = query.filter(models.AuditLog.entity_type == entity_type)

    response.headers["X-Total-Count"] = str(query.count())
    if offset:
        query = query.offset(offset)
    if limit is not None:
        query = query.limit(limit)

    return [
        {
            "id": log.id,
            "entity_type": log.entity_type,
            "entity_id": log.entity_id,
            "action": log.action,
            "old_value": log.old_value,
            "new_value": log.new_value,
            "note": log.note,
            "changed_by_user_id": user.id,
            "changed_by_name": user.full_name,
            "changed_by_role": user.role,
            "created_at": log.created_at,
        }
        for log, user in query.all()
    ]


if __name__ == "__main__":
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from security import verify_password

    engine = create_engine("sqlite:///:memory:")
    models.Base.metadata.create_all(bind=engine)
    db = sessionmaker(bind=engine)()

    admin_user = models.User(full_name="أدمن", email="admin@t.com", password=hash_password("123"), role="admin")
    db.add(admin_user)
    db.commit()

    # 1. إنشاء طالب ودكتور ومعيد ومادة وجهاز
    st1 = create_student(
        schemas.CreateStudentRequest(
            full_name="جمال ناصر", email="jamal@t.com", password="123",
            student_code="ST-01", rfid_uid="CARD-01",
        ),
        db,
    )
    st2 = create_student(
        schemas.CreateStudentRequest(
            full_name="عمر خالد", email="omar@t.com", password="123",
            student_code="ST-02", rfid_uid="CARD-02",
        ),
        db,
    )
    doc = create_lecturer(
        schemas.CreateLecturerRequest(
            full_name="د. أحمد", email="doc@t.com", password="123", department="Systems",
        ),
        db,
    )
    ta = create_ta(
        schemas.CreateTARequest(full_name="م. كريم", email="ta@t.com", password="123"),
        db,
    )
    c1 = create_course(schemas.CreateCourseRequest(course_code="CS101", course_name="Java"), db)
    dev = create_device(
        schemas.CreateDeviceRequest(device_code="ESP-01", location="Hall 1", api_key="SECRET-KEY-1"),
        db,
    )

    # 2. التأكد إن api_key مش بيطلع لا في create ولا list ولا patch (بند 18)
    assert "api_key" not in dev
    resp_dev = Response()
    devs_list = list_devices(resp_dev, None, 0, db)
    assert len(devs_list) == 1 and "api_key" not in devs_list[0]

    # 3. اختبار 409 على كل القيم الفريدة بما فيها إيميل متكرر بين Roles مختلفة (بند 7)
    for dup_call in [
        lambda: create_lecturer(
            schemas.CreateLecturerRequest(full_name="مكرر", email="JAMAL@t.com", password="123"), db
        ),
        lambda: create_student(
            schemas.CreateStudentRequest(
                full_name="مكرر", email="new@t.com", password="123", student_code="ST-01", rfid_uid="X"
            ),
            db,
        ),
        lambda: create_student(
            schemas.CreateStudentRequest(
                full_name="مكرر", email="new2@t.com", password="123", student_code="ST-99", rfid_uid="CARD-01"
            ),
            db,
        ),
        lambda: create_course(schemas.CreateCourseRequest(course_code="cs101", course_name="Dup"), db),
        lambda: create_device(
            schemas.CreateDeviceRequest(device_code="ESP-02", api_key="SECRET-KEY-1"), db
        ),
    ]:
        try:
            dup_call()
            assert False
        except HTTPException as e:
            assert e.status_code == 409

    # 4. اختبار PATCH الجزئي: باسورد و api_key الفاضيين يتسابوا زي ما هم (بند 1)
    old_st_hash = db.query(models.User).filter_by(email="jamal@t.com").first().password
    update_student(st1["id"], schemas.UpdateStudentRequest(full_name="جمال معدل", password=""), db)
    updated_u = db.query(models.User).filter_by(email="jamal@t.com").first()
    assert updated_u.full_name == "جمال معدل" and updated_u.password == old_st_hash
    assert verify_password("123", updated_u.password)

    patched_dev = update_device(dev["id"], schemas.UpdateDeviceRequest(location="Hall 9", api_key=""), db)
    assert patched_dev["location"] == "Hall 9" and "api_key" not in patched_dev
    assert db.query(models.Device).filter_by(id=dev["id"]).first().api_key == "SECRET-KEY-1"

    # 5. تسجيل فردي + تكرار يرجع 409 + Bulk Enroll (بنود 2 و 8)
    enroll_student(schemas.EnrollStudentRequest(student_id=st1["id"], course_id=c1.id), db)
    try:
        enroll_student(schemas.EnrollStudentRequest(student_id=st1["id"], course_id=c1.id), db)
        assert False
    except HTTPException as e:
        assert e.status_code == 409

    bulk = bulk_enroll_students(
        schemas.BulkEnrollRequest(course_id=c1.id, student_ids=[st1["id"], st2["id"], 999]),
        db,
    )
    assert bulk["added"] == [st2["id"]]
    assert bulk["already_enrolled"] == [st1["id"]]
    assert bulk["invalid_student_ids"] == [999]

    # 6. عرض طلاب الكورس + إزالة enrollment + التأكد من تسجيل AuditLog (بنود 3 و 4 و 24)
    resp_cs = Response()
    course_students = list_course_students(c1.id, resp_cs, None, 0, db)
    assert len(course_students) == 2 and resp_cs.headers["X-Total-Count"] == "2"

    remove_course_student(c1.id, st2["id"], db, admin_user)
    assert len(list_course_students(c1.id, Response(), None, 0, db)) == 1
    logs = list_audit_logs(Response(), "enrollment", 10, 0, db)
    assert len(logs) == 1 and logs[0]["action"] == "delete"

    # 7. تعيين الدكتور وتكرار التعيين -> 409 (بند 8)
    assign_lecturer(schemas.AssignLecturerRequest(lecturer_id=doc["id"], course_id=c1.id), db)
    try:
        assign_lecturer(schemas.AssignLecturerRequest(lecturer_id=doc["id"], course_id=c1.id), db)
        assert False
    except HTTPException as e:
        assert e.status_code == 409

    # 8. تعيينات المعيد TA (يقبل List مباشرة أو Object - بند 5 و 6)
    set_ta_assignments(
        ta["id"],
        [schemas.TAAssignmentItem(course_id=c1.id, doctor_id=doc["id"], can_start_sessions=True)],
        db,
    )
    tas_list = list_tas(Response(), None, 0, db)
    assert len(tas_list) == 1 and len(tas_list[0]["assignments"]) == 1
    assert tas_list[0]["assignments"][0]["can_start_sessions"] is True

    # 9. اختبار Pagination للطلاب (بند 19)
    resp_st = Response()
    page1 = list_students(resp_st, 1, 0, db)
    assert len(page1) == 1 and resp_st.headers["X-Total-Count"] == "2"

    # 10. التأكد إن حارس الأدمن يرفض الدكتور بـ 403 (بند 15)
    doc_user = db.query(models.User).filter_by(email="doc@t.com").first()
    try:
        require_roles("admin")(current_user=doc_user)
        assert False
    except HTTPException as e:
        assert e.status_code == 403

    db.close()
    print("✅ كل اختبارات routers/admin.py نجحت 100%!")