from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

import models
from database import get_db
from security import decode_access_token

# auto_error=False عشان نرجّع 401 (مش مسجل دخول) بدل 403 لما التوكين يكون ناقص
bearer_scheme = HTTPBearer(auto_error=False)

AUTH_HEADERS = {"WWW-Authenticate": "Bearer"}


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> models.User:
    """التحقق من الـ JWT Token وجلب المستخدم الحقيقي من الداتابيز"""
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="يجب تسجيل الدخول أولاً",
            headers=AUTH_HEADERS,
        )

    payload = decode_access_token(credentials.credentials)
    if not payload or "sub" not in payload or "role" not in payload:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="جلسة الدخول غير صالحة أو منتهية، سجل دخول مرة أخرى",
            headers=AUTH_HEADERS,
        )

    try:
        user_id = int(payload["sub"])
    except (ValueError, TypeError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="بيانات جلسة الدخول غير صالحة",
            headers=AUTH_HEADERS,
        )

    user = db.query(models.User).filter_by(id=user_id).first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="المستخدم غير موجود",
            headers=AUTH_HEADERS,
        )

    # لو صلاحية المستخدم اتغيرت في الداتابيز، نرفض التوكين القديم فوراً
    if user.role != payload["role"]:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="تم تعديل صلاحيات حسابك، يرجى تسجيل الدخول مرة أخرى",
            headers=AUTH_HEADERS,
        )

    # لو الحساب متعطّل (لو فيه عمود is_active)
    if not getattr(user, "is_active", True):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="هذا الحساب معطّل",
        )

    return user


def require_roles(*allowed_roles: str):
    """حارس الصلاحيات: يتأكد إن دور المستخدم مسموح له يدخل الرابط (admin / lecturer / ta / student)"""
    def role_checker(current_user: models.User = Depends(get_current_user)) -> models.User:
        if current_user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="ليس لديك صلاحية للقيام بهذا الإجراء",
            )
        return current_user

    return role_checker


if __name__ == "__main__":
    from types import SimpleNamespace
    from security import create_access_token

    class FakeQuery:
        def __init__(self, users):
            self._users = users
            self._result = None

        def filter_by(self, **kwargs):
            uid = kwargs.get("id")
            self._result = next((u for u in self._users if u.id == uid), None)
            return self

        def first(self):
            return self._result

    class FakeDB:
        def __init__(self, users):
            self._users = users

        def query(self, _model):
            return FakeQuery(self._users)

    fake_db = FakeDB([
        SimpleNamespace(id=1, role="admin", is_active=True),
        SimpleNamespace(id=2, role="lecturer", is_active=True),
        SimpleNamespace(id=3, role="ta", is_active=True),
        SimpleNamespace(id=4, role="student", is_active=True),
    ])

    # 1. طلب بدون توكين -> لازم يرجّع 401
    try:
        get_current_user(credentials=None, db=fake_db)
        assert False
    except HTTPException as e:
        assert e.status_code == 401

    # 2. توكين مزوّر -> 401
    try:
        get_current_user(
            credentials=HTTPAuthorizationCredentials(scheme="Bearer", credentials="fake.jwt.token"),
            db=fake_db,
        )
        assert False
    except HTTPException as e:
        assert e.status_code == 401

    # 3. توكين دكتور سليم -> ينجح
    lec_token = create_access_token(user_id=2, role="lecturer")
    lec_user = get_current_user(
        credentials=HTTPAuthorizationCredentials(scheme="Bearer", credentials=lec_token),
        db=fake_db,
    )
    assert lec_user.id == 2 and lec_user.role == "lecturer"

    # 4. دكتور يحاول يدخل مسار أدمن -> يترفض بـ 403 (بند 15)
    try:
        require_roles("admin")(current_user=lec_user)
        assert False
    except HTTPException as e:
        assert e.status_code == 403

    # 5. معيد (ta) يدخل مسار للدكتور والمعيد -> ينجح (بند 5 و 6)
    ta_token = create_access_token(user_id=3, role="ta")
    ta_user = get_current_user(
        credentials=HTTPAuthorizationCredentials(scheme="Bearer", credentials=ta_token),
        db=fake_db,
    )
    assert require_roles("lecturer", "ta")(current_user=ta_user).role == "ta"

    # 6. توكين فيه role غير اللي في الداتابيز -> يترفض بـ 401 (بند 13)
    stale_token = create_access_token(user_id=4, role="admin")
    try:
        get_current_user(
            credentials=HTTPAuthorizationCredentials(scheme="Bearer", credentials=stale_token),
            db=fake_db,
        )
        assert False
    except HTTPException as e:
        assert e.status_code == 401

    print("✅ كل اختبارات dependencies.py نجحت 100%!")