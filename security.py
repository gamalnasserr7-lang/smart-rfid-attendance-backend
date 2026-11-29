import hashlib
import hmac
import os
from datetime import datetime, timedelta, timezone
import jwt
from dotenv import load_dotenv

load_dotenv()

# المفتاح السري اللي السيرفر بيوقّع بيه الـ Token (مقروء من ملف .env)
SECRET_KEY = os.getenv("SECRET_KEY", "RFID_ATTENDANCE_SUPER_SECRET_KEY_CHANGE_ME")
ALGORITHM = "HS256"
TOKEN_EXPIRE_HOURS = int(os.getenv("TOKEN_EXPIRE_HOURS", "8"))


def hash_password(password: str) -> str:
    """تحويل الباسورد لنص مشفر مع Salt عشوائي باستخدام PBKDF2-SHA256"""
    salt = os.urandom(16).hex()
    hashed = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        bytes.fromhex(salt),
        100_000,
    ).hex()
    return f"{salt}${hashed}"


def verify_password(plain_password: str, stored_password: str) -> bool:
    """مقارنة الباسورد اللي المستخدم كتبه مع المشفر المحفوظ في الداتابيز"""
    if "$" not in stored_password:
        return False
    salt, original_hash = stored_password.split("$", 1)
    check_hash = hashlib.pbkdf2_hmac(
        "sha256",
        plain_password.encode("utf-8"),
        bytes.fromhex(salt),
        100_000,
    ).hex()
    return hmac.compare_digest(check_hash, original_hash)


def create_access_token(user_id: int, role: str) -> str:
    """إنشاء كارنيه رقمي (JWT) فيه رقم المستخدم وصلاحيته ووقت انتهاءه"""
    payload = {
        "sub": str(user_id),
        "role": role,
        "exp": datetime.now(timezone.utc) + timedelta(hours=TOKEN_EXPIRE_HOURS),
    }
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)


def decode_access_token(token: str) -> dict | None:
    """فحص الـ Token والتأكد إنه سليم ومنتهى صلاحيته لسه مجاش"""
    try:
        return jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
    except jwt.PyJWTError:
        return None


# تجربة سريعة عشان تشوف التشفير والـ Token بعينك
if __name__ == "__main__":
    h1 = hash_password("123")
    h2 = hash_password("123")
    print("تشفير 123 المرة الأولى :", h1)
    print("تشفير 123 المرة التانية:", h2)
    print("هل 123 صح؟:", verify_password("123", h1))
    print("هل 999 صح؟:", verify_password("999", h1))

    token = create_access_token(user_id=2, role="lecturer")
    print("\nالـ JWT Token:", token)
    print("البيانات بعد فكه:", decode_access_token(token))