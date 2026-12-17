from datetime import datetime, timedelta
from sqlalchemy import and_, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import models


def _get_student_name(db: Session, student: models.Student | None) -> str | None:
    if not student:
        return None
    user = db.query(models.User).filter_by(id=student.user_id).first()
    return user.full_name if user else student.student_code


def _build_duplicate_response(db: Session, existing_event: models.AttendanceEvent) -> dict:
    """إرجاع نفس بيانات الحدث المسجل مسبقاً بدون أي تعديل (بند 11 و 12)"""
    student = db.query(models.Student).filter_by(id=existing_event.student_id).first()
    record = (
        db.query(models.AttendanceRecord)
        .filter_by(session_id=existing_event.session_id, student_id=existing_event.student_id)
        .first()
    )
    response = {
        "status": "duplicate",
        "result": "duplicate",
        "reason": "duplicate_event",
        "event_id": existing_event.event_id,
        "session_id": existing_event.session_id,
        "action": existing_event.event_type,
        "student_name": _get_student_name(db, student),
        "message": "هذا الحدث مسجل بالفعل",
    }
    if record:
        response["is_late"] = bool(record.is_late)
        if existing_event.event_type == "check_out":
            response["final_status"] = record.status
    return response


def _find_target_session(
    db: Session,
    device_id: int,
    scan_time: datetime,
    is_offline_sync: bool,
    has_explicit_time: bool,
) -> models.LectureSession | None:
    """تحديد المحاضرة الصح سواء في الأونلاين أو في الـ Offline Sync حسب وقت الضربة"""
    if is_offline_sync and has_explicit_time:
        matched = (
            db.query(models.LectureSession)
            .filter(
                models.LectureSession.device_id == device_id,
                models.LectureSession.start_time <= scan_time,
                or_(
                    models.LectureSession.end_time >= scan_time,
                    and_(
                        models.LectureSession.end_time.is_(None),
                        models.LectureSession.status == "open",
                    ),
                ),
            )
            .order_by(models.LectureSession.start_time.desc())
            .first()
        )
        if matched:
            return matched

    return (
        db.query(models.LectureSession)
        .filter_by(device_id=device_id, status="open")
        .order_by(models.LectureSession.start_time.desc())
        .first()
    )


def process_scan(
    db: Session,
    device: models.Device | None,
    event_id: str,
    rfid_uid: str,
    scanned_at: datetime | None,
    is_offline_sync: bool,
) -> dict:
    clean_event_id = event_id.strip()
    clean_rfid = rfid_uid.strip()

    # 0. التأكد إن الجهاز مسجل ومفعّل (بند 10)
    if not device:
        return {
            "status": "rejected",
            "result": "reject",
            "reason": "device_not_found",
            "event_id": clean_event_id,
            "message": "الجهاز غير مسجل في النظام",
        }
    if not device.is_active:
        return {
            "status": "rejected",
            "result": "reject",
            "reason": "device_inactive",
            "event_id": clean_event_id,
            "message": "هذا الجهاز غير مفعّل حالياً",
        }

    # تحديث آخر اتصال للجهاز
    device.last_seen = datetime.now()
    scan_time = scanned_at.replace(tzinfo=None) if scanned_at else datetime.now()

    # 1. منع تكرار نفس الـ event_id (Idempotent — بند 11 و 12)
    existing_event = (
        db.query(models.AttendanceEvent).filter_by(event_id=clean_event_id).first()
    )
    if existing_event:
        db.commit()
        return _build_duplicate_response(db, existing_event)

    # 2. البحث عن المحاضرة المناسبة على هذا الجهاز
    session = _find_target_session(
        db=db,
        device_id=device.id,
        scan_time=scan_time,
        is_offline_sync=is_offline_sync,
        has_explicit_time=scanned_at is not None,
    )
    if not session:
        db.commit()
        return {
            "status": "rejected",
            "result": "reject",
            "reason": "no_open_session",
            "event_id": clean_event_id,
            "message": "لا توجد جلسة محاضرة مفتوحة على هذا الجهاز",
        }

    # 3. التحقق من كارت الطالب
    student = db.query(models.Student).filter_by(rfid_uid=clean_rfid).first()
    if not student:
        db.commit()
        return {
            "status": "rejected",
            "result": "reject",
            "reason": "card_not_found",
            "event_id": clean_event_id,
            "message": "كارت غير مسجل في النظام",
        }

    student_name = _get_student_name(db, student)

    # 4. التأكد إن الطالب مسجل في المادة
    enrolled = (
        db.query(models.CourseEnrollment)
        .filter_by(student_id=student.id, course_id=session.course_id)
        .first()
    )
    if not enrolled:
        db.commit()
        return {
            "status": "rejected",
            "result": "reject",
            "reason": "not_enrolled",
            "event_id": clean_event_id,
            "student_name": student_name,
            "message": "الطالب غير مسجل في هذا المقرر",
        }

    # 5. فحص سجل حضور الطالب في هذه المحاضرة
    record = (
        db.query(models.AttendanceRecord)
        .filter_by(session_id=session.id, student_id=student.id)
        .first()
    )

    # الحالة الأولى: تسجيل دخول (Check-in)
    if not record or record.check_in_time is None:
        late_deadline = session.start_time + timedelta(minutes=session.late_after_minutes)
        is_late = scan_time > late_deadline

        db.add(
            models.AttendanceEvent(
                event_id=clean_event_id,
                session_id=session.id,
                student_id=student.id,
                device_id=device.id,
                rfid_uid=clean_rfid,
                event_type="check_in",
                scanned_at=scan_time,
                is_offline_sync=is_offline_sync,
            )
        )

        if not record:
            db.add(
                models.AttendanceRecord(
                    session_id=session.id,
                    student_id=student.id,
                    check_in_time=scan_time,
                    is_late=is_late,
                    status="incomplete",
                )
            )
        else:
            record.check_in_time = scan_time
            record.is_late = is_late
            record.status = "incomplete"

        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            concurrent_event = (
                db.query(models.AttendanceEvent).filter_by(event_id=clean_event_id).first()
            )
            if concurrent_event:
                return _build_duplicate_response(db, concurrent_event)
            raise

        return {
            "status": "success",
            "result": "accept",
            "action": "check_in",
            "event_id": clean_event_id,
            "session_id": session.id,
            "is_late": is_late,
            "student_name": student_name,
            "message": "تم تسجيل الدخول (متأخر)" if is_late else "تم تسجيل الدخول بنجاح",
        }

      # الحالة الثانية: تسجيل خروج (Check-out)
    if record.check_out_time is None:
        effective_min_minutes = max(session.min_checkout_minutes or 0, 2)
        min_checkout_time = record.check_in_time + timedelta(minutes=effective_min_minutes)
        if scan_time < min_checkout_time:
            remaining_seconds = int((min_checkout_time - scan_time).total_seconds())
            db.commit()
            return {
                "status": "rejected",
                "result": "reject",
                "reason": "too_soon",
                "action": "too_soon",
                "event_id": clean_event_id,
                "session_id": session.id,
                "student_name": student_name,
                "message": f"مسجل دخول بالفعل. انتظر {effective_min_minutes} دقيقة قبل الخروج (متبقي {remaining_seconds} ثانية)",
            }


        db.add(
            models.AttendanceEvent(
                event_id=clean_event_id,
                session_id=session.id,
                student_id=student.id,
                device_id=device.id,
                rfid_uid=clean_rfid,
                event_type="check_out",
                scanned_at=scan_time,
                is_offline_sync=is_offline_sync,
            )
        )
        record.check_out_time = scan_time
        record.status = "late" if record.is_late else "present"

        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            concurrent_event = (
                db.query(models.AttendanceEvent).filter_by(event_id=clean_event_id).first()
            )
            if concurrent_event:
                return _build_duplicate_response(db, concurrent_event)
            raise

        return {
            "status": "success",
            "result": "accept",
            "action": "check_out",
            "event_id": clean_event_id,
            "session_id": session.id,
            "final_status": record.status,
            "student_name": student_name,
            "message": "تم تسجيل الخروج بنجاح",
        }

    # الحالة الثالثة: سجل دخول وخروج بالفعل
    db.commit()
    return {
        "status": "rejected",
        "result": "reject",
        "reason": "already_completed",
        "action": "already_completed",
        "event_id": clean_event_id,
        "student_name": student_name,
        "message": "تم تسجيل حضورك وخروجك بالفعل في هذه المحاضرة",
    }


if __name__ == "__main__":
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    engine = create_engine("sqlite:///:memory:")
    models.Base.metadata.create_all(bind=engine)
    db = sessionmaker(bind=engine)()

    # تجهيز بيانات وهمية في الرام
    u_doc = models.User(full_name="د. أحمد", email="doc@test.com", password="x", role="lecturer")
    u_st1 = models.User(full_name="جمال ناصر", email="st1@test.com", password="x", role="student")
    u_st2 = models.User(full_name="طالب غير مسجل", email="st2@test.com", password="x", role="student")
    db.add_all([u_doc, u_st1, u_st2])
    db.commit()

    doc = models.Lecturer(user_id=u_doc.id)
    st1 = models.Student(user_id=u_st1.id, student_code="S1", rfid_uid="CARD-1")
    st2 = models.Student(user_id=u_st2.id, student_code="S2", rfid_uid="CARD-2")
    course = models.Course(course_code="CS101", course_name="Java")
    dev_active = models.Device(device_code="ESP-1", api_key="K1", is_active=True)
    dev_off = models.Device(device_code="ESP-2", api_key="K2", is_active=False)
    db.add_all([doc, st1, st2, course, dev_active, dev_off])
    db.commit()

    db.add(models.CourseEnrollment(student_id=st1.id, course_id=course.id))
    db.commit()

    # 1. جهاز غير مفعّل -> reject
    r = process_scan(db, dev_off, "ev-0", "CARD-1", None, False)
    assert r["result"] == "reject" and r["reason"] == "device_inactive"

    # 2. مفيش محاضرة مفتوحة -> reject
    r = process_scan(db, dev_active, "ev-1", "CARD-1", None, False)
    assert r["result"] == "reject" and r["reason"] == "no_open_session"

    # فتح محاضرة الساعة 10:00
    t0 = datetime(2026, 12, 4, 10, 0, 0)
    sess = models.LectureSession(
        course_id=course.id, lecturer_id=doc.id, device_id=dev_active.id,
        start_time=t0, status="open", late_after_minutes=15, min_checkout_minutes=2,
    )
    db.add(sess)
    db.commit()

    # 3. كارت مش مسجل -> reject
    r = process_scan(db, dev_active, "ev-2", "UNKNOWN", t0 + timedelta(minutes=1), False)
    assert r["result"] == "reject" and r["reason"] == "card_not_found"

    # 4. طالب مش مسجل في المادة -> reject
    r = process_scan(db, dev_active, "ev-3", "CARD-2", t0 + timedelta(minutes=1), False)
    assert r["result"] == "reject" and r["reason"] == "not_enrolled"

    # 5. تسجيل دخول سليم -> accept
    r = process_scan(db, dev_active, "ev-in", "CARD-1", t0 + timedelta(minutes=5), False)
    assert r["result"] == "accept" and r["action"] == "check_in" and r["is_late"] is False

    # 6. تكرار نفس الـ event_id -> duplicate بدون إدخال جديد (بند 11)
    r_dup = process_scan(db, dev_active, "ev-in", "CARD-1", t0 + timedelta(minutes=5), False)
    assert r_dup["result"] == "duplicate" and r_dup["action"] == "check_in"
    assert db.query(models.AttendanceEvent).count() == 1

    # 7. محاولة خروج بدري (بعد دقيقة واحدة) -> reject (too_soon)
    r = process_scan(db, dev_active, "ev-early", "CARD-1", t0 + timedelta(minutes=6), False)
    assert r["result"] == "reject" and r["reason"] == "too_soon"

    # 8. خروج سليم بعد 30 دقيقة -> accept (present)
    r = process_scan(db, dev_active, "ev-out", "CARD-1", t0 + timedelta(minutes=35), False)
    assert r["result"] == "accept" and r["action"] == "check_out" and r["final_status"] == "present"

    # 9. ضربة تالتة -> reject (already_completed)
    r = process_scan(db, dev_active, "ev-3rd", "CARD-1", t0 + timedelta(minutes=40), False)
    assert r["result"] == "reject" and r["reason"] == "already_completed"

    # 10. اختبار Offline Sync لمحاضرة مقفولة حتى لو فيه محاضرة تانية مفتوحة حالياً (بند 12)
    sess.end_time = t0 + timedelta(hours=1)
    sess.status = "closed"
    sess2 = models.LectureSession(
        course_id=course.id, lecturer_id=doc.id, device_id=dev_active.id,
        start_time=t0 + timedelta(hours=2), status="open",
    )
    db.add(sess2)
    db.commit()
    # إعادة إرسال حدث قديم من المحاضرة الأولى -> يرجع duplicate بدون ما يتحسب على المحاضرة التانية
    r_sync_dup = process_scan(db, dev_active, "ev-in", "CARD-1", t0 + timedelta(minutes=5), True)
    assert r_sync_dup["result"] == "duplicate" and r_sync_dup["session_id"] == sess.id

    db.close()
    print("✅ كل اختبارات services/attendance_service.py نجحت 100%!")