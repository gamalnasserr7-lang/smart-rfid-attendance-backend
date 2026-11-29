from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

import models
import schemas
from database import get_db
from security import verify_password, create_access_token
from dependencies import get_current_user

router = APIRouter(prefix="/api", tags=["Auth"])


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
    return info


@router.post("/login")
def login(data: schemas.LoginRequest, db: Session = Depends(get_db)):
    user = db.query(models.User).filter_by(email=data.email).first()
    if not user or not verify_password(data.password, user.password):
        raise HTTPException(status_code=401, detail="البريد الإلكتروني أو كلمة المرور غير صحيحة")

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