from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from routers import auth, iot, lecturer, student, admin

app = FastAPI(title="Smart RFID Attendance System API", version="2.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(iot.router)
app.include_router(lecturer.router)
app.include_router(student.router)
app.include_router(admin.router)


@app.get("/", tags=["Health"])
def health_check():
    return {"status": "ok", "message": "Smart RFID Attendance API v2.0 is running"}
import os

@app.get("/api/check-env")
def check_env():
    url = os.getenv("DATABASE_URL", "MISSING")
    return {
        "length": len(url),
        "starts_with": url[:16],
        "pass_tail": url.split("@")[0][-6:] if "@" in url else "NO_AT",
        "host": url.split("@")[1] if "@" in url else "NO_AT"
    }




































