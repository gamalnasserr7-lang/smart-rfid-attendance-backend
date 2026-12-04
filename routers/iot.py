from datetime import datetime
import hmac

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

import models
import schemas
from database import get_db
from services.attendance_service import process_scan

router = APIRouter(prefix="/api/attendance", tags=["IoT Device"])


def _authenticate_device(db: Session, device_code: str, api_key: str) -> models.Device:
    """التحقق من هوية الجهاز ومفتاحه وتفعيله (بند 10)"""
    device = (
        db.query(models.Device)
        .filter_by(device_code=device_code.strip())
        .first()
    )
    if not device or not hmac.compare_digest(device.api_key, api_key.strip()):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="جهاز غير مصرح له أو مفتاح أمان خاطئ",
        )
    if not device.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="هذا الجهاز معطّل حالياً من قبل الإدارة",
        )
    return device


def _naive_dt(dt: datetime) -> datetime:
    """توحيد صيغة الوقت عشان ترتيب ضربات الـ Offline Sync ميضربش Error"""
    return dt.replace(tzinfo=None)


@router.post("/scan")
def scan_card(data: schemas.ScanRequest, db: Session = Depends(get_db)):
    device = _authenticate_device(db, data.device_code, data.api_key)

    return process_scan(
        db=db,
        device=device,
        event_id=data.event_id,
        rfid_uid=data.rfid_uid,
        scanned_at=data.scanned_at,
        is_offline_sync=data.is_offline_sync,
    )


@router.post("/sync")
def offline_sync(data: schemas.OfflineSyncRequest, db: Session = Depends(get_db)):
    device = _authenticate_device(db, data.device_code, data.api_key)

    if not data.events:
        device.last_seen = datetime.now()
        db.commit()
        return {
            "synced_count": 0,
            "accepted_count": 0,
            "duplicate_count": 0,
            "rejected_count": 0,
            "results": [],
        }

    # ترتيب الضربات زمنياً عشان الدخول يتسجل قبل الخروج حتى لو وصلوا متلخبطين
    sorted_events = sorted(data.events, key=lambda e: _naive_dt(e.scanned_at))

    results = []
    accepted_count = 0
    duplicate_count = 0
    rejected_count = 0

    for item in sorted_events:
        res = process_scan(
            db=db,
            device=device,
            event_id=item.event_id,
            rfid_uid=item.rfid_uid,
            scanned_at=item.scanned_at,
            is_offline_sync=True,
        )
        outcome = res.get("result")
        if outcome == "accept":
            accepted_count += 1
        elif outcome == "duplicate":
            duplicate_count += 1
        else:
            rejected_count += 1

        results.append({**res, "event_id": item.event_id})

    return {
        "synced_count": len(results),
        "accepted_count": accepted_count,
        "duplicate_count": duplicate_count,
        "rejected_count": rejected_count,
        "results": results,
    }


if __name__ == "__main__":
    from datetime import timedelta, timezone
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    engine = create_engine("sqlite:///:memory:")
    models.Base.metadata.create_all(bind=engine)
    db = sessionmaker(bind=engine)()

    # تجهيز بيانات وهمية في الرام
    u_doc = models.User(full_name="د. أحمد", email="doc@test.com", password="x", role="lecturer")
    u_st = models.User(full_name="جمال ناصر", email="st@test.com", password="x", role="student")
    db.add_all([u_doc, u_st])
    db.commit()

    doc = models.Lecturer(user_id=u_doc.id)
    st = models.Student(user_id=u_st.id, student_code="S1", rfid_uid="UID-100")
    course = models.Course(course_code="SYS101", course_name="Systems")
    dev_ok = models.Device(device_code="ESP-01", api_key="SECRET-1", is_active=True)
    dev_off = models.Device(device_code="ESP-02", api_key="SECRET-2", is_active=False)
    db.add_all([doc, st, course, dev_ok, dev_off])
    db.commit()

    db.add(models.CourseEnrollment(student_id=st.id, course_id=course.id))
    t0 = datetime(2026, 12, 4, 10, 0, 0)
    db.add(
        models.LectureSession(
            course_id=course.id, lecturer_id=doc.id, device_id=dev_ok.id,
            start_time=t0, status="open", late_after_minutes=15, min_checkout_minutes=2,
        )
    )
    db.commit()

    # 1. مفتاح غلط -> 401
    try:
        scan_card(
            schemas.ScanRequest(event_id="e0", device_code="ESP-01", api_key="WRONG", rfid_uid="UID-100"),
            db=db,
        )
        assert False
    except HTTPException as e:
        assert e.status_code == 401

    # 2. جهاز معطّل بمفتاح صح -> 403
    try:
        scan_card(
            schemas.ScanRequest(event_id="e0", device_code="ESP-02", api_key="SECRET-2", rfid_uid="UID-100"),
            db=db,
        )
        assert False
    except HTTPException as e:
        assert e.status_code == 403

    # 3. مسح كارت مباشر + تكرار نفس الـ event_id -> accept ثم duplicate (بند 10 و 11)
    r1 = scan_card(
        schemas.ScanRequest(
            event_id="live-1", device_code="ESP-01", api_key="SECRET-1",
            rfid_uid="UID-100", scanned_at=t0 + timedelta(minutes=5),
        ),
        db=db,
    )
    assert r1["result"] == "accept" and r1["action"] == "check_in"

    r1_again = scan_card(
        schemas.ScanRequest(
            event_id="live-1", device_code="ESP-01", api_key="SECRET-1",
            rfid_uid="UID-100", scanned_at=t0 + timedelta(minutes=5),
        ),
        db=db,
    )
    assert r1_again["result"] == "duplicate"

    # 4. Offline Sync بأحداث غير مرتبة + صيغ وقت مختلفة + حدث مكرر (بند 12)
    sync_payload = schemas.OfflineSyncRequest(
        device_code="ESP-01",
        api_key="SECRET-1",
        events=[
            # خروج بـ timezone-aware
            schemas.OfflineEventItem(
                event_id="sync-out", rfid_uid="UID-100",
                scanned_at=(t0 + timedelta(minutes=30)).replace(tzinfo=timezone.utc),
            ),
            # تكرار لحدث قديم بـ timezone-naive
            schemas.OfflineEventItem(
                event_id="live-1", rfid_uid="UID-100",
                scanned_at=t0 + timedelta(minutes=5),
            ),
        ],
    )
    sync_res = offline_sync(sync_payload, db=db)
    assert sync_res["synced_count"] == 2
    assert sync_res["accepted_count"] == 1 and sync_res["duplicate_count"] == 1

    # 5. إعادة إرسال نفس الـ Batch تاني (Retry) -> كلها duplicate وبدون أي double insert
    retry_res = offline_sync(sync_payload, db=db)
    assert retry_res["accepted_count"] == 0 and retry_res["duplicate_count"] == 2
    assert db.query(models.AttendanceEvent).count() == 2

    db.close()
    print("✅ كل اختبارات routers/iot.py نجحت 100%!")