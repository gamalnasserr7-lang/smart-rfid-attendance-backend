from database import SessionLocal
import models
from security import hash_password


def seed_data():
    db = SessionLocal()
    try:
        # لو البيانات موجودة قبل كده، نتأكد بس إن كل الباسوردات متشفرة
        existing_users = db.query(models.User).all()
        if existing_users:
            updated = 0
            for u in existing_users:
                if "$" not in u.password:
                    u.password = hash_password(u.password)
                    updated += 1
            if updated > 0:
                db.commit()
                print(f"تم تشفير باسورد {updated} مستخدم بنجاح!")
            else:
                print("كل الباسوردات متشفرة بالفعل!")
            return

        # 1. إنشاء أدمن
        admin = models.User(
            full_name="System Admin",
            email="admin@uni.edu",
            password=hash_password("123"),
            role="admin",
        )
        db.add(admin)

        # 2. إنشاء دكتور
        dr_user = models.User(
            full_name="Dr. Ahmed Hassan",
            email="dr.ahmed@uni.edu",
            password=hash_password("123"),
            role="lecturer",
        )
        db.add(dr_user)
        db.flush()

        lecturer = models.Lecturer(user_id=dr_user.id, department="Systems & Computers")
        db.add(lecturer)

        # 3. إنشاء 3 طلاب
        students_info = [
            ("Ali Mohamed", "ali@uni.edu", "401001", "AA11BB22"),
            ("Omar Khaled", "omar@uni.edu", "401002", "CC33DD44"),
            ("Youssef Adel", "youssef@uni.edu", "401003", "EE55FF66"),
        ]
        created_students = []
        for name, email, code, rfid in students_info:
            u = models.User(
                full_name=name,
                email=email,
                password=hash_password("123"),
                role="student",
            )
            db.add(u)
            db.flush()
            s = models.Student(user_id=u.id, student_code=code, rfid_uid=rfid)
            db.add(s)
            db.flush()
            created_students.append(s)

        # 4. إنشاء مادة وربطها بالدكتور وأول طالبين
        course = models.Course(course_code="CS101", course_name="Embedded Systems")
        db.add(course)
        db.flush()

        db.add(models.LecturerCourse(lecturer_id=lecturer.id, course_id=course.id))
        db.add(models.CourseEnrollment(student_id=created_students[0].id, course_id=course.id))
        db.add(models.CourseEnrollment(student_id=created_students[1].id, course_id=course.id))

        # 5. تسجيل جهاز ESP32
        device = models.Device(
            device_code="ESP32_HALL_1",
            location="Hall 1",
            api_key="SECRET_KEY_123",
            is_active=True,
        )
        db.add(device)

        db.commit()
        print("SEED DATA INSERTED WITH HASHED PASSWORDS!")
    finally:
        db.close()


if __name__ == "__main__":
    seed_data()