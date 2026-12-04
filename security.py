import hashlib
import hmac
import os
from datetime import datetime, timedelta, timezone
import jwt
from dotenv import load_dotenv

load_dotenv()

SECRET_KEY = os.getenv("SECRET_KEY")
if not SECRET_KEY:
    raise RuntimeError("SECRET_KEY is missing! Add it to .env and Vercel Environment Variables.")

ALGORITHM = "HS256"
TOKEN_EXPIRE_HOURS = int(os.getenv("TOKEN_EXPIRE_HOURS", "8"))
PBKDF2_ITERATIONS = 100_000


def hash_password(password: str) -> str:
    """تشفير الباسورد بـ PBKDF2-SHA256 مع Salt عشوائي (بدون حد أدنى للطول عشان حسابات الـ demo)"""
    salt = os.urandom(16).hex()
    hashed = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        bytes.fromhex(salt),
        PBKDF2_ITERATIONS,
    ).hex()
    return f"{salt}${hashed}"


def verify_password(plain_password: str, stored_password: str | None) -> bool:
    """مقارنة الباسورد المكتوب بالمشفر في الداتابيز بأمان وبدون Crash"""
    if not plain_password or not stored_password or "$" not in stored_password:
        return False
    try:
        salt, original_hash = stored_password.split("$", 1)
        salt_bytes = bytes.fromhex(salt)
    except ValueError:
        return False

    check_hash = hashlib.pbkdf2_hmac(
        "sha256",
        plain_password.encode("utf-8"),
        salt_bytes,
        PBKDF2_ITERATIONS,
    ).hex()
    return hmac.compare_digest(check_hash, original_hash)


def create_access_token(
    user_id: int,
    role: str,
    expires_delta: timedelta | None = None,
) -> str:
    """إنشاء JWT Token فيه الهوية والصلاحية وتاريخ الإصدار والانتهاء"""
    now = datetime.now(timezone.utc)
    expire = now + (expires_delta or timedelta(hours=TOKEN_EXPIRE_HOURS))
    payload = {
        "sub": str(user_id),
        "role": role,
        "iat": now,
        "exp": expire,
    }
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)


def decode_access_token(token: str) -> dict | None:
    """فك التوكين والتأكد من التوقيع والصلاحية ووجود البيانات الأساسية"""
    try:
        return jwt.decode(
            token,
            SECRET_KEY,
            algorithms=[ALGORITHM],
            options={"require": ["exp", "sub", "role"]},
        )
    except jwt.PyJWTError:
        return None


if __name__ == "__main__":
    # 1. اختبار تشفير الباسورد ومطابقته
    h1 = hash_password("123")
    h2 = hash_password("123")
    assert h1 != h2, "الـ Salt مش عشوائي!"
    assert verify_password("123", h1) is True
    assert verify_password("999", h1) is False

    # 2. اختبار حماية السيرفر من الباسوردات البايظة أو الفاضية (بدون Crash)
    assert verify_password("123", "123") is False
    assert verify_password("123", "bad_hex$1234") is False
    assert verify_password("123", None) is False

    # 3. اختبار التوكين السليم، المزوّر، والمنتهي
    valid_token = create_access_token(user_id=2, role="lecturer")
    decoded = decode_access_token(valid_token)
    assert decoded is not None and decoded["sub"] == "2" and decoded["role"] == "lecturer"
    assert decode_access_token(valid_token + "tampered") is None

    expired_token = create_access_token(user_id=2, role="lecturer", expires_delta=timedelta(seconds=-1))
    assert decode_access_token(expired_token) is None

    print("✅ كل اختبارات security.py نجحت 100%!")