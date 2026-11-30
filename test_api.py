import json
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
BASE_URL = "https://smart-rfid-attendance-backend.vercel.app"
DEVICE_CODE = "ESP32_HALL_1"
DEVICE_API_KEY = "SECRET_KEY_123"


def request(method, path, body=None, token=None):
    url = BASE_URL + path
    headers = {}
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = f"Bearer {token}"

    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req) as resp:
            raw = resp.read().decode("utf-8-sig")
            try:
                return resp.status, json.loads(raw)
            except json.JSONDecodeError:
                return resp.status, raw
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", errors="ignore")
        try:
            return e.code, json.loads(raw)
        except json.JSONDecodeError:
            return e.code, raw
    except urllib.error.URLError:
        print("❌ السيرفر مش شغال! شغّل uvicorn الأول وبعدين جرّب تاني.")
        sys.exit(1)


def check(name, condition, detail=""):
    if condition:
        print(f"✅ {name}")
    else:
        print(f"❌ فشل اختبار: {name} -> {detail}")
        sys.exit(1)


def login(email, password="123"):
    status, data = request("POST", "/api/login", {"email": email, "password": password})
    check(f"تسجيل الدخول ({email})", status == 200 and "access_token" in data, data)
    return data["access_token"], data["user"]


def main():
    print("\n🚀 جاري اختبار نظام الحضور الذكي بالكامل...\n")

    # 1. Health check
    status, data = request("GET", "/")
    check("1. السيرفر شغال (Health Check)", status == 200 and data.get("status") == "ok", data)

    # 2. Unauthorized access blocked
    status, _ = request("GET", "/api/admin/students")
    check("2. منع الدخول بدون Token (401)", status == 401, status)

    # 3. Login for all roles
    admin_token, _ = login("admin@uni.edu")
    lecturer_token, lecturer_user = login("dr.ahmed@uni.edu")
    ali_token, ali_user = login("ali@uni.edu")
    _, omar_user = login("omar@uni.edu")

    # 4. RBAC: Student cannot access Admin routes
    status, _ = request("GET", "/api/admin/students", token=ali_token)
    check("3. منع الطالب من دخول لوحة الأدمن (403)", status == 403, status)

    # 5. IDOR privacy: Ali cannot view Omar's attendance
    status, _ = request("GET", f"/api/students/{omar_user['student_id']}/attendance", token=ali_token)
    check("4. حماية الخصوصية: منع طالب من رؤية غياب زميله (403)", status == 403, status)

    status, _ = request("GET", f"/api/students/{ali_user['student_id']}/attendance", token=ali_token)
    check("5. الطالب يقدر يشوف سجل حضوره الشخصي (200)", status == 200, status)

    # Close any previously open sessions before starting a clean test
    _, existing_sessions = request("GET", "/api/sessions", token=admin_token)
    for s in existing_sessions:
        if s.get("status") == "open":
            request("POST", f"/api/sessions/{s['session_id']}/end", token=admin_token)

    # Fetch IDs dynamically
    _, courses = request("GET", f"/api/lecturers/{lecturer_user['lecturer_id']}/courses", token=lecturer_token)
    _, devices = request("GET", "/api/admin/devices", token=admin_token)
    course_id = courses[0]["id"]
    device_id = next(d["id"] for d in devices if d["device_code"] == DEVICE_CODE)

    # 6. Start a lecture session
    status, session_data = request(
        "POST",
        "/api/sessions/start",
        {
            "course_id": course_id,
            "lecturer_id": lecturer_user["lecturer_id"],
            "device_id": device_id,
            "late_after_minutes": 15,
            "min_checkout_minutes": 2,
        },
        token=lecturer_token,
    )
    check("6. فتح محاضرة جديدة بواسطة الدكتور", status == 200 and "session_id" in session_data, session_data)
    session_id = session_data["session_id"]

    ts = int(time.time())
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    checkin_time = (now + timedelta(minutes=1)).isoformat(timespec="seconds")
    checkout_time = (now + timedelta(minutes=10)).isoformat(timespec="seconds")

    # 7. Online check-in (Ali - enrolled)
    evt_in = f"test_in_{ts}"
    status, scan_res = request(
        "POST",
        "/api/attendance/scan",
        {
            "event_id": evt_in,
            "device_code": DEVICE_CODE,
            "api_key": DEVICE_API_KEY,
            "rfid_uid": "AA11BB22",
            "scanned_at": checkin_time,
            "is_offline_sync": False,
        },
    )
    check("7. تسجيل دخول طالب مسجل (Check-in)", status == 200 and scan_res.get("action") == "check_in", scan_res)

    # 8. Duplicate event_id protection
    status, dup_res = request(
        "POST",
        "/api/attendance/scan",
        {
            "event_id": evt_in,
            "device_code": DEVICE_CODE,
            "api_key": DEVICE_API_KEY,
            "rfid_uid": "AA11BB22",
            "scanned_at": checkin_time,
            "is_offline_sync": False,
        },
    )
    check("8. منع تكرار نفس الضربة (Duplicate Protection)", status == 200 and dup_res.get("status") == "duplicate", dup_res)

    # 9. Reject unenrolled student (Youssef)
    status, rej_res = request(
        "POST",
        "/api/attendance/scan",
        {
            "event_id": f"test_un_{ts}",
            "device_code": DEVICE_CODE,
            "api_key": DEVICE_API_KEY,
            "rfid_uid": "EE55FF66",
            "scanned_at": checkin_time,
            "is_offline_sync": False,
        },
    )
    check("9. رفض طالب غير مسجل في المادة (Rejected)", status == 200 and rej_res.get("status") == "rejected", rej_res)

    # 10. Offline Sync check-out (Ali)
    status, sync_res = request(
        "POST",
        "/api/attendance/sync",
        {
            "device_code": DEVICE_CODE,
            "api_key": DEVICE_API_KEY,
            "events": [
                {"event_id": f"test_out_{ts}", "rfid_uid": "AA11BB22", "scanned_at": checkout_time}
            ],
        },
    )
    check(
        "10. مزامنة أوفلاين وتسجيل خروج (Offline Sync Check-out)",
        status == 200 and sync_res.get("synced_count") == 1 and sync_res["results"][0].get("final_status") == "present",
        sync_res,
    )

    # 11. End session (Omar automatically marked absent)
    status, end_res = request("POST", f"/api/sessions/{session_id}/end", token=lecturer_token)
    check("11. إنهاء المحاضرة وتسجيل الغياب أوتوماتيك", status == 200, end_res)

    # 12. JSON Report + CSV Export
    status, report = request("GET", f"/api/sessions/{session_id}/report", token=lecturer_token)
    summary = report.get("summary", {}) if isinstance(report, dict) else {}
    check(
        "12. تقرير الجلسة JSON (1 حاضر + 1 غايب)",
        status == 200 and summary.get("present") == 1 and summary.get("absent", 0) >= 1,
        report,
    )

    status, csv_text = request("GET", f"/api/sessions/{session_id}/report/csv", token=lecturer_token)
    check("13. تصدير التقرير لملف Excel CSV", status == 200 and "Student Code" in str(csv_text), csv_text)

    print("\n🎉 مبروك! كل الـ 13 اختبار نجحوا بنسبة 100% — السيرفر جاهز للربط والتسليم!\n")


if __name__ == "__main__":
    main()