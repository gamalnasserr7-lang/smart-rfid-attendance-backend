import os

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from routers import admin, auth, iot, lecturer, student

load_dotenv()

DEFAULT_LOCAL_ORIGINS = "http://localhost:3000,http://localhost:5173"


def get_allowed_origins(raw_origins: str | None = None) -> list[str]:
    """قراءة روابط الـ Frontend المسموح لها فقط (بند 23) ومنع فتحها بـ *"""
    source = raw_origins if raw_origins is not None else os.getenv("ALLOWED_ORIGINS", DEFAULT_LOCAL_ORIGINS)
    origins = [origin.strip().rstrip("/") for origin in source.split(",") if origin.strip()]

    if not origins:
        raise RuntimeError("ALLOWED_ORIGINS is empty! Add your frontend URL to .env and Vercel.")
    if "*" in origins:
        raise RuntimeError("Wildcard '*' is not allowed in ALLOWED_ORIGINS. Specify exact frontend URL(s).")

    return origins


ALLOWED_ORIGINS = get_allowed_origins()

app = FastAPI(title="Smart RFID Attendance System")

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Accept", "X-API-Key"],
    expose_headers=["X-Total-Count"],
)

app.include_router(auth.router)
app.include_router(iot.router)
app.include_router(lecturer.router)
app.include_router(student.router)
app.include_router(admin.router)


@app.get("/", tags=["Health"])
def health_check():
    return {"status": "ok", "message": "Smart RFID Attendance API v2.0 is running"}


if __name__ == "__main__":
    # 1. اختبار تنضيف الروابط (شيل المسافات والـ / الأخيرة)
    parsed = get_allowed_origins(" https://my-front.vercel.app/ , http://localhost:5173/ ")
    assert parsed == ["https://my-front.vercel.app", "http://localhost:5173"]

    # 2. التأكد إن فتح CORS بـ * مرفوض تماماً (بند 23)
    try:
        get_allowed_origins("*")
        assert False
    except RuntimeError:
        pass

    # 3. التأكد إن إعدادات CORS في التطبيق مقفولة وتسمح بقراءة X-Total-Count (بند 19 و 23)
    cors_mw = next((m for m in app.user_middleware if m.cls is CORSMiddleware), None)
    assert cors_mw is not None
    cors_opts = getattr(cors_mw, "kwargs", getattr(cors_mw, "options", {}))
    assert "*" not in cors_opts["allow_origins"]
    assert "PATCH" in cors_opts["allow_methods"] and "DELETE" in cors_opts["allow_methods"]
    assert "X-Total-Count" in cors_opts["expose_headers"]

    # 4. اختبار مسار الفحص الأساسي
    assert health_check()["status"] == "ok"

    print("✅ كل اختبارات main.py نجحت 100%! الروابط المسموحة حالياً:", ALLOWED_ORIGINS)
from extra_routes import router as extra_router
app.include_router(extra_router)
