# Smart Student Attendance System Using RFID (Backend)

A RESTful backend API built with **FastAPI** and **MySQL** for a Smart RFID Attendance System integrating **ESP32/Arduino hardware** and a **Web Frontend**.

## Key Features
- **Normalized Database Schema:** 10 relational MySQL tables managed via SQLAlchemy ORM (`users`, `students`, `lecturers`, `courses`, `course_enrollments`, `lecturer_courses`, `devices`, `lecture_sessions`, `attendance_events`, `attendance_records`).
- **Authentication & Security:** PBKDF2-SHA256 salted password hashing, JWT authentication, and Role-Based Access Control (RBAC) for `admin`, `lecturer`, and `student` roles.
- **Hardware Integration & Offline Sync:** Real-time RFID card scanning (`/api/attendance/scan`) and batch offline synchronization (`/api/attendance/sync`) with duplicate event protection (`event_id`).
- **Automated Attendance Rules:** Supports late arrival detection, minimum checkout interval validation, and automatic absence marking when a lecture session closes.
- **Reporting:** Session attendance summaries in JSON and downloadable Excel-compatible CSV reports.

## Tech Stack
- **Framework:** FastAPI + Uvicorn
- **Database:** MySQL + SQLAlchemy + PyMySQL
- **Security:** PyJWT + PBKDF2-SHA256 + `python-dotenv`

## Project Structure
```text
attendance_backend/
├── main.py                  # FastAPI entry point & CORS setup
├── database.py              # MySQL engine & session configuration
├── models.py                # 10 SQLAlchemy ORM tables
├── schemas.py               # Pydantic request/response models
├── security.py              # Password hashing & JWT utilities
├── dependencies.py          # Auth & RBAC dependencies
├── seed.py                  # Initial test data generator
├── test_api.py              # Automated 13-scenario integration test suite
├── routers/                 # Modular endpoints (auth, iot, lecturer, student, admin)
└── services/                # Core attendance processing logic