from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

import models
import schemas
from database import get_db
from services.attendance_service import process_scan

router = APIRouter(prefix="/api/attendance", tags=["IoT Device"])


@router.post("/scan")
def scan_card(data: schemas.ScanRequest, db: Session = Depends(get_db)):
    device = db.query(models.Device).filter_by(device_code=data.device_code, is_active=True).first()
    if not device or device.api_key != data.api_key:
        raise HTTPException(status_code=401, detail="جهاز غير مصرح له أو مفتاح أمان خاطئ")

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
    device = db.query(models.Device).filter_by(device_code=data.device_code, is_active=True).first()
    if not device or device.api_key != data.api_key:
        raise HTTPException(status_code=401, detail="جهاز غير مصرح له أو مفتاح أمان خاطئ")

    sorted_events = sorted(data.events, key=lambda e: e.scanned_at)
    results = []
    for item in sorted_events:
        res = process_scan(
            db=db,
            device=device,
            event_id=item.event_id,
            rfid_uid=item.rfid_uid,
            scanned_at=item.scanned_at,
            is_offline_sync=True,
        )
        results.append({"event_id": item.event_id, **res})

    return {"synced_count": len(results), "results": results}