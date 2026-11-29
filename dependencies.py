from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.orm import Session

import models
from database import get_db
from security import decode_access_token

# ده اللي هيطلع زرار القفل (Authorize) في صفحة /docs عشان نختبر الـ Token
bearer_scheme = HTTPBearer()


def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> models.User:
    """التحقق من الـ Token وجلب المستخدم الحالي من الداتابيز"""
    token = credentials.credentials
    payload = decode_access_token(token)
    if not payload or "sub" not in payload:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="جلسة الدخول غير صالحة أو منتهية، سجل دخول مرة أخرى",
        )

    user = db.query(models.User).filter_by(id=int(payload["sub"])).first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="المستخدم غير موجود",
        )
    return user


def require_roles(*allowed_roles: str):
    """التأكد إن دور المستخدم مسموح له يدخل الرابط ده (admin / lecturer / student)"""
    def role_checker(current_user: models.User = Depends(get_current_user)) -> models.User:
        if current_user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="ليس لديك صلاحية للقيام بهذا الإجراء",
            )
        return current_user

    return role_checker