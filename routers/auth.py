from collections import defaultdict
import threading
import time

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func
from sqlalchemy.orm import Session

import models
import schemas
from database import get_db
from dependencies import get_current_user
from security import create_access_token, verify_password

router = APIRouter(prefix="/api", tags=["Auth"])

# إعدادات Rate Limit للـ Login (بند 22): بحد أقصى 5 محاولات فاشلة لكل حساب خلال 5 دقائق
LOGIN_WINDOW_SECONDS = 300
LOGIN_MAX_ATTEMPTS_PER_ACCOUNT = 5
LOGIN_MAX_ATTEMPTS_PER_IP = 30

_rate_lock = threading.Lock()
_failed_by_account: dict[tuple[str, str], list[float]] = defaultdict(list)
_failed_by_ip: dict[str, list[float]] = defaultdict(list)


def _get_client_ip(request: Request) -> str:
    """قراءة IP المستخدم الحقيقي (مع دعم Vercel Proxy)"""
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _prune_old(timestamps: list[float], now: float) -> list[float]:
    cutoff = now - LOGIN_WINDOW_SECONDS
    return [t for t in timestamps if t > cutoff]


def _check_rate_limit(client_ip: str, email: str) -> None:
    now = time.monotonic()
    account_key = (client_ip, email)
    with _rate_lock:
        acc_attempts = _prune_old(_failed_by_account[account_key], now)
        ip_attempts = _prune_old(_failed_by_ip[client_ip], now)
        _failed_by_account[account_key] = acc_attempts
        _failed_by_ip[client_ip] = ip_attempts

        if len(acc_attempts) >= LOGIN_MAX_ATTEMPTS_PER_ACCOUNT or len(ip_attempts) >= LOGIN_MAX_ATTEMPTS_PER_IP:
            oldest = acc_attempts[0] if len(acc_attempts) >= LOGIN_MAX_ATTEMPTS_PER_ACCOUNT else ip_attempts[0]
            retry_after = max(1, int(LOGIN_WINDOW_SECONDS - (now - oldest)))
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"محاولات تسجيل دخول كثيرة، حاول مرة أخرى بعد {retry_after} ثانية",
                headers={"Retry-After": str(retry_after)},
            )


def _record_failed_attempt(client_ip: str, email: str) -> None:
    now = time.monotonic()
    with _rate_lock:
        _failed_by_account[(client_ip, email)].append(now)
        _failed_by_ip[client_ip].append(now)


def _clear_failed_attempts(client_ip: str, email: str) -> None:
    with _rate_lock:
        _failed_by_account.pop((client_ip, email), None)


def _find_user_by_email(db: Session, normalized_email: str) -> models.User | None:
    return (
        db.query(models.User)
        .filter(func.lower(models.User.email) == normalized_email)
        .first()
    )


def _build_user_info(user: models.User, db: Session) -> dict:
    info = {
        "user_id": user.id,
        "full_name": user.full_name,
        "email": user.email,
        "role": user.role,
    }
    if user.role == "student":
        student = db.query(models.Student).filter_by(user_id=user.id).first()
        info["student_id"] = student.id if student else None
    elif user.role == "lecturer":
        lecturer = db.query(models.Lecturer).filter_by(user_id=user.id).first()
        info["lecturer_id"] = lecturer.id if lecturer else None
    elif user.role == "ta":
        ta_model = getattr(models, "TAAssignment", None)
        if ta_model is not None:
            assignments = db.query(ta_model).filter_by(ta_id=user.id).all()
            info["assignments"] = [
                {
                    "course_id": a.course_id,
                    "doctor_id": a.doctor_id,
                    "can_start_sessions": bool(a.can_start_sessions),
                }
                for a in assignments
            ]
        else:
            info["assignments"] = []
    return info


@router.post("/login")
def login(data: schemas.LoginRequest, request: Request, db: Session = Depends(get_db)):
    normalized_email = data.email.strip().lower()
    client_ip = _get_client_ip(request)

    _check_rate_limit(client_ip, normalized_email)

    user = _find_user_by_email(db, normalized_email)
    if not user or not verify_password(data.password, user.password):
        _record_failed_attempt(client_ip, normalized_email)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="البريد الإلكتروني أو كلمة المرور غير صحيحة",
        )

    if not getattr(user, "is_active", True):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="هذا الحساب معطّل",
        )

    _clear_failed_attempts(client_ip, normalized_email)
    token = create_access_token(user_id=user.id, role=user.role)
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": _build_user_info(user, db),
    }


@router.get("/me")
def get_me(
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return _build_user_info(current_user, db)


if __name__ == "__main__":
    from types import SimpleNamespace
    from security import hash_password

    class FakeQuery:
        def __init__(self, rows):
            self._rows = rows
            self._filtered = rows

        def filter_by(self, **kwargs):
            self._filtered = [
                r for r in self._rows if all(getattr(r, k, None) == v for k, v in kwargs.items())
            ]
            return self

        def first(self):
            return self._filtered[0] if self._filtered else None

        def all(self):
            return self._filtered

    class FakeDB:
        def __init__(self, store):
            self._store = store

        def query(self, model):
            return FakeQuery(self._store.get(model, []))

    users = [
        SimpleNamespace(id=2, full_name="د. أحمد", email="dr@azhar.edu.eg", password=hash_password("123"), role="lecturer", is_active=True),
        SimpleNamespace(id=3, full_name="م. كريم", email="ta@azhar.edu.eg", password=hash_password("123"), role="ta", is_active=True),
        SimpleNamespace(id=4, full_name="حساب معطل", email="off@azhar.edu.eg", password=hash_password("123"), role="student", is_active=False),
    ]
    fake_db = FakeDB({
        models.Lecturer: [SimpleNamespace(id=10, user_id=2)],
        models.Student: [],
    })
    _find_user_by_email = lambda _db, email: next((u for u in users if u.email == email), None)
    fake_req = SimpleNamespace(headers={"x-forwarded-for": "10.0.0.1"}, client=None)

    # 1. تسجيل دخول سليم حتى لو الإيميل حروف كبيرة أو فيه مسافات
    res = login(SimpleNamespace(email="  DR@Azhar.edu.eg  ", password="123"), fake_req, fake_db)
    assert res["token_type"] == "bearer" and res["user"]["lecturer_id"] == 10

    # 2. حساب معطّل -> 403
    try:
        login(SimpleNamespace(email="off@azhar.edu.eg", password="123"), fake_req, fake_db)
        assert False
    except HTTPException as e:
        assert e.status_code == 403

    # 3. اختبار الـ Rate Limit بعد 5 محاولات غلط -> 429
    for _ in range(LOGIN_MAX_ATTEMPTS_PER_ACCOUNT):
        try:
            login(SimpleNamespace(email="dr@azhar.edu.eg", password="wrong"), fake_req, fake_db)
            assert False
        except HTTPException as e:
            assert e.status_code == 401

    try:
        login(SimpleNamespace(email="dr@azhar.edu.eg", password="123"), fake_req, fake_db)
        assert False
    except HTTPException as e:
        assert e.status_code == 429 and "Retry-After" in e.headers

    # 4. اختبار /me ودعم دور الـ TA
    me_ta = get_me(current_user=users[1], db=fake_db)
    assert me_ta["role"] == "ta" and "assignments" in me_ta

    print("✅ كل اختبارات routers/auth.py نجحت 100%!")