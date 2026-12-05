from datetime import datetime
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship

from database import Base


class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True, index=True)
    full_name = Column(String(100), nullable=False)
    email = Column(String(100), unique=True, index=True, nullable=False)
    password = Column(String(255), nullable=False)
    role = Column(String(20), nullable=False)  # admin | lecturer | ta | student
    created_at = Column(DateTime, default=datetime.now)


class Student(Base):
    __tablename__ = "students"
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), unique=True, nullable=False)
    student_code = Column(String(50), unique=True, nullable=False)
    rfid_uid = Column(String(50), unique=True, index=True, nullable=False)

    user = relationship("User")


class Lecturer(Base):
    __tablename__ = "lecturers"
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), unique=True, nullable=False)
    department = Column(String(100), nullable=True)

    user = relationship("User")


class Course(Base):
    __tablename__ = "courses"
    id = Column(Integer, primary_key=True, index=True)
    course_code = Column(String(50), unique=True, nullable=False)
    course_name = Column(String(150), nullable=False)


class CourseEnrollment(Base):
    __tablename__ = "course_enrollments"
    id = Column(Integer, primary_key=True, index=True)
    student_id = Column(Integer, ForeignKey("students.id"), nullable=False)
    course_id = Column(Integer, ForeignKey("courses.id"), nullable=False)
    __table_args__ = (UniqueConstraint("student_id", "course_id", name="uq_student_course"),)

    student = relationship("Student")
    course = relationship("Course")


class LecturerCourse(Base):
    __tablename__ = "lecturer_courses"
    id = Column(Integer, primary_key=True, index=True)
    lecturer_id = Column(Integer, ForeignKey("lecturers.id"), nullable=False)
    course_id = Column(Integer, ForeignKey("courses.id"), nullable=False)
    __table_args__ = (UniqueConstraint("lecturer_id", "course_id", name="uq_lecturer_course"),)

    lecturer = relationship("Lecturer")
    course = relationship("Course")


class TAAssignment(Base):
    """ربط المعيد (TA) بالمواد والدكاترة وصلاحية بدء المحاضرات (بند 6)"""
    __tablename__ = "ta_assignments"
    id = Column(Integer, primary_key=True, index=True)
    ta_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    course_id = Column(Integer, ForeignKey("courses.id"), nullable=False, index=True)
    doctor_id = Column(Integer, ForeignKey("lecturers.id"), nullable=False, index=True)
    can_start_sessions = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime, default=datetime.now, nullable=False)
    __table_args__ = (
        UniqueConstraint("ta_id", "course_id", "doctor_id", name="uq_ta_course_doctor"),
    )

    ta = relationship("User", foreign_keys=[ta_id])
    course = relationship("Course")
    doctor = relationship("Lecturer")


class Device(Base):
    __tablename__ = "devices"
    id = Column(Integer, primary_key=True, index=True)
    device_code = Column(String(50), unique=True, index=True, nullable=False)
    location = Column(String(100), nullable=True)
    api_key = Column(String(100), unique=True, nullable=False)  # فريد لكل جهاز (بند 7)
    is_active = Column(Boolean, default=True)
    last_seen = Column(DateTime, nullable=True)


class LectureSession(Base):
    __tablename__ = "lecture_sessions"
    id = Column(Integer, primary_key=True, index=True)
    course_id = Column(Integer, ForeignKey("courses.id"), nullable=False)
    lecturer_id = Column(Integer, ForeignKey("lecturers.id"), nullable=False)
    device_id = Column(Integer, ForeignKey("devices.id"), nullable=False)
    start_time = Column(DateTime, default=datetime.now, nullable=False)
    end_time = Column(DateTime, nullable=True)
    status = Column(String(20), default="open", nullable=False)  # open | closed
    late_after_minutes = Column(Integer, default=15, nullable=False)
    min_checkout_minutes = Column(Integer, default=2, nullable=False)

    course = relationship("Course")
    lecturer = relationship("Lecturer")
    device = relationship("Device")


class AttendanceEvent(Base):
    __tablename__ = "attendance_events"
    id = Column(Integer, primary_key=True, index=True)
    event_id = Column(String(100), unique=True, index=True, nullable=False)
    session_id = Column(Integer, ForeignKey("lecture_sessions.id"), nullable=False)
    student_id = Column(Integer, ForeignKey("students.id"), nullable=False)
    device_id = Column(Integer, ForeignKey("devices.id"), nullable=False)
    rfid_uid = Column(String(50), nullable=False)
    event_type = Column(String(20), nullable=False)  # check_in | check_out
    scanned_at = Column(DateTime, default=datetime.now, nullable=False)
    is_offline_sync = Column(Boolean, default=False)


class AttendanceRecord(Base):
    __tablename__ = "attendance_records"
    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(Integer, ForeignKey("lecture_sessions.id"), nullable=False)
    student_id = Column(Integer, ForeignKey("students.id"), nullable=False)
    check_in_time = Column(DateTime, nullable=True)
    check_out_time = Column(DateTime, nullable=True)
    is_late = Column(Boolean, default=False, nullable=False)
    status = Column(String(20), default="incomplete", nullable=False)  # present | late | incomplete | absent
    __table_args__ = (UniqueConstraint("session_id", "student_id", name="uq_session_student"),)

    session = relationship("LectureSession")
    student = relationship("Student")


class AuditLog(Base):
    """سجل تتبع أي تعديل في الحضور أو الدرجات: مين عدّل وإمتى (بند 24)"""
    __tablename__ = "audit_logs"
    id = Column(Integer, primary_key=True, index=True)
    entity_type = Column(String(50), nullable=False, index=True)  # attendance | grade | enrollment
    entity_id = Column(Integer, nullable=False, index=True)
    action = Column(String(30), nullable=False)  # create | update | delete
    changed_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    old_value = Column(Text, nullable=True)
    new_value = Column(Text, nullable=True)
    note = Column(String(255), nullable=True)
    created_at = Column(DateTime, default=datetime.now, nullable=False)

    changed_by = relationship("User", foreign_keys=[changed_by_user_id])

class CourseMarksScheme(Base):
    __tablename__ = "course_marks_schemes"
    id = Column(Integer, primary_key=True, index=True)
    course_id = Column(Integer, ForeignKey("courses.id"), unique=True, nullable=False, index=True)
    scheme_json = Column(Text, nullable=False)
    updated_at = Column(DateTime, default=datetime.now, onupdate=datetime.now, nullable=False)

    course = relationship("Course")
if __name__ == "__main__":
    from sqlalchemy import create_engine
    from sqlalchemy.exc import IntegrityError
    from sqlalchemy.orm import sessionmaker

    # داتابيز وهمية في الرام عشان نختبر كل الجداول والقيود من غير ما نلمس MySQL
    test_engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=test_engine)
    TestSession = sessionmaker(bind=test_engine)
    db = TestSession()

    # 1. إنشاء دكتور ومعيد ومادة وجهاز
    u_doc = User(full_name="د. محمد", email="doc@azhar.edu.eg", password="h1", role="lecturer")
    u_ta = User(full_name="م. علي", email="ta@azhar.edu.eg", password="h2", role="ta")
    db.add_all([u_doc, u_ta])
    db.commit()

    doc = Lecturer(user_id=u_doc.id, department="Systems")
    course = Course(course_code="SYS101", course_name="Digital Logic")
    dev = Device(device_code="DEV-01", location="Hall 1", api_key="KEY-111")
    db.add_all([doc, course, dev])
    db.commit()

    # 2. اختبار جدول ربط المعيدين (بند 6)
    ta_assign = TAAssignment(ta_id=u_ta.id, course_id=course.id, doctor_id=doc.id, can_start_sessions=True)
    db.add(ta_assign)
    db.commit()
    assert ta_assign.ta.role == "ta" and ta_assign.doctor.user.full_name == "د. محمد"

    # 3. اختبار منع تكرار api_key للأجهزة (بند 7)
    db.add(Device(device_code="DEV-02", location="Hall 2", api_key="KEY-111"))
    try:
        db.commit()
        assert False
    except IntegrityError:
        db.rollback()

    # 4. اختبار علاقة اسم الدكتور مع السيشن (بند 20)
    sess = LectureSession(course_id=course.id, lecturer_id=doc.id, device_id=dev.id)
    db.add(sess)
    db.commit()
    assert sess.lecturer.user.full_name == "د. محمد" and sess.course.course_code == "SYS101"

    # 5. اختبار جدول سجل التعديلات AuditLog (بند 24)
    log = AuditLog(
        entity_type="attendance",
        entity_id=1,
        action="update",
        changed_by_user_id=u_doc.id,
        old_value="absent",
        new_value="present",
        note="تعديل يدوي بعد المراجعة",
    )
    db.add(log)
    db.commit()
    assert log.changed_by.email == "doc@azhar.edu.eg"

    db.close()
    print("✅ كل اختبارات models.py نجحت 100%!")