from datetime import datetime
from typing import Optional, List
from pydantic import BaseModel


# 1. بيانات تسجيل الدخول
class LoginRequest(BaseModel):
    email: str
    password: str


# 2. بيانات فتح محاضرة جديدة من موقع الدكتور
class StartSessionRequest(BaseModel):
    course_id: int
    lecturer_id: int
    device_id: int
    late_after_minutes: int = 15    # بعد كام دقيقة يتحسب متأخر
    min_checkout_minutes: int = 2   # أقل وقت قبل السماح بالخروج (منع الضربة المزدوجة)


# 3. بيانات ضربة الكارت اللي بتيجي من جهاز الـ ESP32
class ScanRequest(BaseModel):
    event_id: str                           # رقم مميز للضربة لمنع التكرار
    device_code: str                        # كود الجهاز مثل ESP32_HALL_1
    api_key: str                            # مفتاح أمان الجهاز
    rfid_uid: str                           # رقم كارت الطالب
    scanned_at: Optional[datetime] = None   # الوقت من ساعة RTC (لو فاضي السيرفر ياخد وقته)
    is_offline_sync: bool = False           # هل الضربة كانت متخزنة على الميموري كارد؟


# 4. مزامنة مجموعة ضربات مع بعض بعد ما النت يرجع (Offline Sync Batch)
class OfflineEventItem(BaseModel):
    event_id: str
    rfid_uid: str
    scanned_at: datetime


class OfflineSyncRequest(BaseModel):
    device_code: str
    api_key: str
    events: List[OfflineEventItem]


# 5. بيانات الإضافة من لوحة تحكم الأدمن
class CreateStudentRequest(BaseModel):
    full_name: str
    email: str
    password: str
    student_code: str
    rfid_uid: str


class CreateLecturerRequest(BaseModel):
    full_name: str
    email: str
    password: str
    department: Optional[str] = None


class CreateCourseRequest(BaseModel):
    course_code: str
    course_name: str


class EnrollStudentRequest(BaseModel):
    student_id: int
    course_id: int


class AssignLecturerRequest(BaseModel):
    lecturer_id: int
    course_id: int


class CreateDeviceRequest(BaseModel):
    device_code: str
    location: Optional[str] = None
    api_key: str