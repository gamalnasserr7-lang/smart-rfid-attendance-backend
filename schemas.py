from datetime import datetime
from typing import List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator


def _clean_required_str(value: str, field_label: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{field_label} لا يمكن أن يكون فارغاً")
    return cleaned


def _clean_email(value: str) -> str:
    cleaned = value.strip().lower()
    if "@" not in cleaned or "." not in cleaned.split("@")[-1]:
        raise ValueError("صيغة البريد الإلكتروني غير صحيحة")
    return cleaned


def _empty_to_none(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned if cleaned else None


# ==========================================
# 1. تسجيل الدخول (Auth)
# ==========================================
class LoginRequest(BaseModel):
    email: str
    password: str = Field(..., min_length=1)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, v: str) -> str:
        return _clean_email(v)


# ==========================================
# 2. المحاضرات والحضور (Sessions & Attendance)
# ==========================================
class StartSessionRequest(BaseModel):
    course_id: int
    device_id: int
    # اختياري ويتجاهله السيرفر للدكتور عشان ياخد هويته من الـ Token فقط (بند 17)
    lecturer_id: Optional[int] = None
    late_after_minutes: int = Field(default=15, ge=0, le=300)
    min_checkout_minutes: int = Field(default=2, ge=0, le=300)


class ManualAttendanceUpdateRequest(BaseModel):
    """لتعديل حالة حضور طالب يدوياً مع تسجيل السبب في AuditLog (بند 24)"""
    status: Literal["present", "late", "incomplete", "absent"]
    note: Optional[str] = Field(default=None, max_length=255)


# ==========================================
# 3. جهاز الـ ESP32 (Scan & Offline Sync)
# ==========================================
class ScanRequest(BaseModel):
    event_id: str
    device_code: str
    api_key: str
    rfid_uid: str
    scanned_at: Optional[datetime] = None
    is_offline_sync: bool = False

    @field_validator("event_id", "device_code", "api_key", "rfid_uid")
    @classmethod
    def validate_non_empty(cls, v: str) -> str:
        return _clean_required_str(v, "الحقل")


class OfflineEventItem(BaseModel):
    event_id: str
    rfid_uid: str
    scanned_at: datetime

    @field_validator("event_id", "rfid_uid")
    @classmethod
    def validate_non_empty(cls, v: str) -> str:
        return _clean_required_str(v, "الحقل")


class OfflineSyncRequest(BaseModel):
    device_code: str
    api_key: str
    events: List[OfflineEventItem]

    @field_validator("device_code", "api_key")
    @classmethod
    def validate_non_empty(cls, v: str) -> str:
        return _clean_required_str(v, "الحقل")


# ==========================================
# 4. إضافة بيانات من الأدمن (Create)
# ==========================================
class CreateStudentRequest(BaseModel):
    full_name: str
    email: str
    password: str = Field(..., min_length=1)  # بدون حد أدنى للطول عشان حسابات الـ demo (بند 21)
    student_code: str
    rfid_uid: str

    @field_validator("full_name", "student_code", "rfid_uid")
    @classmethod
    def validate_text(cls, v: str) -> str:
        return _clean_required_str(v, "الحقل")

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        return _clean_email(v)


class CreateLecturerRequest(BaseModel):
    full_name: str
    email: str
    password: str = Field(..., min_length=1)
    department: Optional[str] = None

    @field_validator("full_name")
    @classmethod
    def validate_name(cls, v: str) -> str:
        return _clean_required_str(v, "الاسم")

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        return _clean_email(v)

    @field_validator("department")
    @classmethod
    def validate_dept(cls, v: Optional[str]) -> Optional[str]:
        return _empty_to_none(v)


class CreateTARequest(BaseModel):
    """إنشاء حساب معيد جديد (بند 5 و 6)"""
    full_name: str
    email: str
    password: str = Field(..., min_length=1)

    @field_validator("full_name")
    @classmethod
    def validate_name(cls, v: str) -> str:
        return _clean_required_str(v, "الاسم")

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        return _clean_email(v)


class CreateCourseRequest(BaseModel):
    course_code: str
    course_name: str

    @field_validator("course_code", "course_name")
    @classmethod
    def validate_text(cls, v: str) -> str:
        return _clean_required_str(v, "الحقل")


class CreateDeviceRequest(BaseModel):
    device_code: str
    location: Optional[str] = None
    api_key: str

    @field_validator("device_code", "api_key")
    @classmethod
    def validate_text(cls, v: str) -> str:
        return _clean_required_str(v, "الحقل")

    @field_validator("location")
    @classmethod
    def validate_location(cls, v: Optional[str]) -> Optional[str]:
        return _empty_to_none(v)


# ==========================================
# 5. التعديل الجزئي من الأدمن (PATCH - بند 1 و 5)
# ==========================================
class UpdateStudentRequest(BaseModel):
    full_name: Optional[str] = None
    email: Optional[str] = None
    password: Optional[str] = None
    student_code: Optional[str] = None
    rfid_uid: Optional[str] = None

    @field_validator("full_name", "student_code", "rfid_uid")
    @classmethod
    def validate_optional_text(cls, v: Optional[str]) -> Optional[str]:
        return None if v is None else _clean_required_str(v, "الحقل")

    @field_validator("email")
    @classmethod
    def validate_optional_email(cls, v: Optional[str]) -> Optional[str]:
        return None if v is None else _clean_email(v)

    @field_validator("password")
    @classmethod
    def ignore_empty_password(cls, v: Optional[str]) -> Optional[str]:
        # لو الباسورد جه فاضي أو مسافات، يتحول None عشان يتساب زي ما هو (بند 1)
        return _empty_to_none(v)


class UpdateLecturerRequest(BaseModel):
    full_name: Optional[str] = None
    email: Optional[str] = None
    password: Optional[str] = None
    department: Optional[str] = None

    @field_validator("full_name")
    @classmethod
    def validate_optional_name(cls, v: Optional[str]) -> Optional[str]:
        return None if v is None else _clean_required_str(v, "الاسم")

    @field_validator("email")
    @classmethod
    def validate_optional_email(cls, v: Optional[str]) -> Optional[str]:
        return None if v is None else _clean_email(v)

    @field_validator("password", "department")
    @classmethod
    def empty_to_none(cls, v: Optional[str]) -> Optional[str]:
        return _empty_to_none(v)


class UpdateTARequest(BaseModel):
    full_name: Optional[str] = None
    email: Optional[str] = None
    password: Optional[str] = None

    @field_validator("full_name")
    @classmethod
    def validate_optional_name(cls, v: Optional[str]) -> Optional[str]:
        return None if v is None else _clean_required_str(v, "الاسم")

    @field_validator("email")
    @classmethod
    def validate_optional_email(cls, v: Optional[str]) -> Optional[str]:
        return None if v is None else _clean_email(v)

    @field_validator("password")
    @classmethod
    def ignore_empty_password(cls, v: Optional[str]) -> Optional[str]:
        return _empty_to_none(v)


class UpdateCourseRequest(BaseModel):
    course_code: Optional[str] = None
    course_name: Optional[str] = None

    @field_validator("course_code", "course_name")
    @classmethod
    def validate_optional_text(cls, v: Optional[str]) -> Optional[str]:
        return None if v is None else _clean_required_str(v, "الحقل")


class UpdateDeviceRequest(BaseModel):
    device_code: Optional[str] = None
    location: Optional[str] = None
    api_key: Optional[str] = None
    is_active: Optional[bool] = None

    @field_validator("device_code")
    @classmethod
    def validate_optional_code(cls, v: Optional[str]) -> Optional[str]:
        return None if v is None else _clean_required_str(v, "كود الجهاز")

    @field_validator("api_key", "location")
    @classmethod
    def ignore_empty_values(cls, v: Optional[str]) -> Optional[str]:
        # لو api_key جه فاضي، يتحول None عشان يتساب زي ما هو (بند 1)
        return _empty_to_none(v)


# ==========================================
# 6. ربط الطلاب والدكاترة والمعيدين (Enroll & Assign)
# ==========================================
class EnrollStudentRequest(BaseModel):
    student_id: int
    course_id: int


class BulkEnrollRequest(BaseModel):
    """تسجيل مجموعة طلاب في مادة دفعة واحدة (بند 2)"""
    course_id: int
    student_ids: List[int] = Field(..., min_length=1)


class AssignLecturerRequest(BaseModel):
    lecturer_id: int
    course_id: int


class TAAssignmentItem(BaseModel):
    """عنصر واحد في قائمة تعيينات المعيد (بند 5 و 6)"""
    course_id: int
    doctor_id: int
    can_start_sessions: bool = False


class UpdateTAAssignmentsRequest(BaseModel):
    assignments: List[TAAssignmentItem]


# ==========================================
# 7. قوالب الردود الآمنة (Response Schemas)
# ==========================================
class DeviceOut(BaseModel):
    """رد بيانات الجهاز بدون api_key نهائياً (بند 18)"""
    model_config = ConfigDict(from_attributes=True)

    id: int
    device_code: str
    location: Optional[str] = None
    is_active: bool
    last_seen: Optional[datetime] = None


if __name__ == "__main__":
    from types import SimpleNamespace
    from pydantic import ValidationError

    # 1. تسجيل الدخول ينضّف الإيميل ويقبل باسورد 123 (بند 21)
    login = LoginRequest(email="  DR@Azhar.EDU.EG ", password="123")
    assert login.email == "dr@azhar.edu.eg" and login.password == "123"

    # 2. بدء المحاضرة يشتغل من غير lecturer_id (بند 17)
    s1 = StartSessionRequest(course_id=1, device_id=2)
    assert s1.lecturer_id is None and s1.late_after_minutes == 15

    # 3. PATCH: لو password أو api_key جت فاضية تتحول None عشان متتغيرش (بند 1)
    upd_st = UpdateStudentRequest(full_name="  أحمد علي  ", password="   ")
    assert upd_st.full_name == "أحمد علي" and upd_st.password is None

    upd_dev = UpdateDeviceRequest(location="Hall 3", api_key="")
    assert upd_dev.location == "Hall 3" and upd_dev.api_key is None

    # 4. اختبار Bulk Enroll وتعيينات المعيدين (بند 2 و 5)
    bulk = BulkEnrollRequest(course_id=5, student_ids=[1, 2, 3])
    assert len(bulk.student_ids) == 3

    ta_assign = UpdateTAAssignmentsRequest(
        assignments=[TAAssignmentItem(course_id=5, doctor_id=2, can_start_sessions=True)]
    )
    assert ta_assign.assignments[0].can_start_sessions is True

    # 5. اختبار إخفاء api_key تماماً في DeviceOut (بند 18)
    fake_device = SimpleNamespace(
        id=1, device_code="ESP-01", location="Hall 1", api_key="TOP_SECRET", is_active=True, last_seen=None
    )
    dumped = DeviceOut.model_validate(fake_device).model_dump()
    assert "api_key" not in dumped and dumped["device_code"] == "ESP-01"

    # 6. رفض إيميل غلط أو كارت فاضي
    for bad_call in [
        lambda: LoginRequest(email="not-an-email", password="123"),
        lambda: ScanRequest(event_id="ev1", device_code="D1", api_key="K1", rfid_uid="   "),
    ]:
        try:
            bad_call()
            assert False
        except ValidationError:
            pass

    print("✅ كل اختبارات schemas.py نجحت 100%!")