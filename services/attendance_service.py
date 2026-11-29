from datetime import datetime, timedelta
from sqlalchemy.orm import Session
import models


def process_scan(
    db: Session,
    device: models.Device,
    event_id: str,
    rfid_uid: str,
    scanned_at: datetime | None,
    is_offline_sync: bool,
):
    # تحديث آخر اتصال للجهاز عشان لوحة الأدمن تعرف إنه أونلاين
    device.last_seen = datetime.now()
    scan_time = scanned_at.replace(tzinfo=None) if scanned_at else datetime.now()

    # 1. منع تكرار نفس الحدث (حماية الـ Offline Sync)
    existing_event = db.query(models.AttendanceEvent).filter_by(event_id=event_id).first()
    if existing_event:
        db.commit()
        return {"status": "duplicate", "message": "هذا الحدث مسجل بالفعل"}

    # 2. البحث عن الجلسة المفتوحة على هذا الجهاز
    session = (
        db.query(models.LectureSession)
        .filter_by(device_id=device.id, status="open")
        .first()
    )
    # في حالة الـ Offline Sync لو المحاضرة كانت اتقفلت قبل ما النت يرجع
    if not session and is_offline_sync:
        session = (
            db.query(models.LectureSession)
            .filter(
                models.LectureSession.device_id == device.id,
                models.LectureSession.start_time <= scan_time,
                models.LectureSession.end_time >= scan_time,
            )
            .first()
        )
    if not session:
        db.commit()
        return {"status": "rejected", "message": "لا توجد جلسة محاضرة مفتوحة على هذا الجهاز"}

    # 3. التحقق من كارت الطالب
    student = db.query(models.Student).filter_by(rfid_uid=rfid_uid).first()
    if not student:
        db.commit()
        return {"status": "rejected", "message": "كارت غير مسجل في النظام"}

    student_user = db.query(models.User).filter_by(id=student.user_id).first()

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
            "student_name": student_user.full_name,
            "message": "الطالب غير مسجل في هذا المقرر",
        }

    # 5. هل دي ضربة دخول ولا خروج؟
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
                event_id=event_id,
                session_id=session.id,
                student_id=student.id,
                device_id=device.id,
                rfid_uid=rfid_uid,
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

        db.commit()
        return {
            "status": "success",
            "action": "check_in",
            "is_late": is_late,
            "student_name": student_user.full_name,
            "message": "تم تسجيل الدخول (متأخر)" if is_late else "تم تسجيل الدخول بنجاح",
        }

    # الحالة الثانية: تسجيل خروج (Check-out)
    if record.check_out_time is None:
        min_checkout_time = record.check_in_time + timedelta(minutes=session.min_checkout_minutes)
        if scan_time < min_checkout_time:
            db.commit()
            return {
                "status": "rejected",
                "action": "too_soon",
                "student_name": student_user.full_name,
                "message": f"مسجل دخول بالفعل. انتظر {session.min_checkout_minutes} دقيقة قبل الخروج",
            }

        db.add(
            models.AttendanceEvent(
                event_id=event_id,
                session_id=session.id,
                student_id=student.id,
                device_id=device.id,
                rfid_uid=rfid_uid,
                event_type="check_out",
                scanned_at=scan_time,
                is_offline_sync=is_offline_sync,
            )
        )
        record.check_out_time = scan_time
        record.status = "late" if record.is_late else "present"
        db.commit()

        return {
            "status": "success",
            "action": "check_out",
            "final_status": record.status,
            "student_name": student_user.full_name,
            "message": "تم تسجيل الخروج بنجاح",
        }

    # الحالة الثالثة: سجل دخول وخروج بالفعل
    db.commit()
    return {
        "status": "rejected",
        "action": "already_completed",
        "student_name": student_user.full_name,
        "message": "تم تسجيل حضورك وخروجك بالفعل في هذه المحاضرة",
    }