import re
import inspect
import models
import security
from database import SessionLocal

FIVE_STUDENTS = [
    ("محمد احمد محمد المتولي", "89B3C301"),
    ("نجاح خالد نجاح صديق حسن", "11B137AA"),
    ("جمال ناصر جمال جمعه", "2E9EC301"),
    ("عبد الرحمن محمد عبد الشكور علي شكر", "9612F705"),
    ("عبدالرحمن سعد سعيد إبراهيم", "D7732C1F"),
]


def normalize_words(text: str) -> list[str]:
    if not text:
        return []
    text = text.strip()
    text = re.sub(r"[أإآ]", "ا", text)
    text = text.replace("ة", "ه").replace("ى", "ي")
    text = re.sub(r"عبد\s+", "عبد", text)
    return text.split()


def normalize_compact(text: str) -> str:
    return "".join(normalize_words(text))


def hash_default_password(raw: str = "123456") -> str:
    for name, fn in inspect.getmembers(security, inspect.isfunction):
        if "hash" in name.lower() and "verify" not in name.lower():
            try:
                return fn(raw)
            except Exception:
                pass
    return raw


def find_matching_user(users, name_col: str, target_name: str):
    target_compact = normalize_compact(target_name)
    target_words = normalize_words(target_name)

    # 1. تطابق كامل بدون مسافات
    for u in users:
        if normalize_compact(getattr(u, name_col) or "") == target_compact:
            return u

    # 2. تطابق جزئي (لو الاسم في الداتابيز ثلاثي أو خماسي) بشرط يكون نتيجة واحدة بس
    candidates = []
    for u in users:
        u_name = getattr(u, name_col) or ""
        u_compact = normalize_compact(u_name)
        u_words = normalize_words(u_name)
        if not u_compact:
            continue
        if (
            target_compact in u_compact
            or u_compact in target_compact
            or (len(target_words) >= 3 and len(u_words) >= 3 and target_words[:3] == u_words[:3])
        ):
            candidates.append(u)

    if len(candidates) == 1:
        return candidates[0]
    return None


def main():
    Student = models.Student
    User = models.User

    user_cols = set(User.__table__.columns.keys())
    name_col = next((c for c in ("full_name", "name", "student_name") if c in user_cols), None)
    if not name_col:
        raise RuntimeError(f"أعمدة User الموجودة هي: {sorted(user_cols)} — ابعتها نعدّل السكربت.")

    uid_nullable = Student.__table__.c["rfid_uid"].nullable
    code_nullable = Student.__table__.c["student_code"].nullable
    db = SessionLocal()

    try:
        all_users = db.query(User).all()

        # معرفة قيمة role بتاعة الطالب من أي طالب موجود في الداتابيز
        sample_student_user = (
            db.query(User).join(Student, Student.user_id == User.id).first()
        )
        student_role_val = (
            getattr(sample_student_user, "role", "student")
            if sample_student_user and "role" in user_cols
            else "student"
        )
        default_pw = hash_default_password("123456")

        for idx, (full_name, uid) in enumerate(FIVE_STUDENTS, start=1):
            uid = uid.strip().upper()
            user = find_matching_user(all_users, name_col, full_name)
            student = (
                db.query(Student).filter(Student.user_id == user.id).first()
                if user
                else None
            )

            # لو فيه طالب تاني ماسك نفس الـ UID نفكّه الأول عشان قيد الـ Unique
            conflict = db.query(Student).filter(Student.rfid_uid == uid).first()
            if conflict and (student is None or conflict.id != student.id):
                conflict.rfid_uid = None if uid_nullable else f"OLD_{conflict.id}"
                db.flush()

            if student:
                student.rfid_uid = uid
                status = f"تم تحديث الـ UID (طابق الاسم: {getattr(user, name_col)})"
            else:
                if not user:
                    user_data = {name_col: full_name}
                    if "username" in user_cols:
                        user_data["username"] = f"rfid_student_{uid.lower()}"
                    if "email" in user_cols:
                        user_data["email"] = f"rfid_{uid.lower()}@student.local"
                    for pw_col in ("password_hash", "hashed_password", "password"):
                        if pw_col in user_cols:
                            user_data[pw_col] = default_pw
                            break
                    if "role" in user_cols:
                        user_data["role"] = student_role_val
                    if "is_active" in user_cols:
                        user_data["is_active"] = True

                    user = User(**user_data)
                    db.add(user)
                    db.flush()
                    all_users.append(user)

                student = Student(
                    user_id=user.id,
                    rfid_uid=uid,
                    student_code=None if code_nullable else f"RFID-{idx:02d}-{uid[:4]}",
                )
                db.add(student)
                db.flush()
                status = "تمت إضافته جديد"

            print(f"✅ [{status}] {full_name}  -->  {uid}")

        db.commit()

        print("\n📋 تأكيد القراءة من قاعدة البيانات الأونلاين:")
        for _, uid in FIVE_STUDENTS:
            row = (
                db.query(Student, User)
                .join(User, Student.user_id == User.id)
                .filter(Student.rfid_uid == uid)
                .first()
            )
            if row:
                st, u = row
                print(
                    f"   • StudentID={st.id} | Code={st.student_code} | {getattr(u, name_col)} | UID={st.rfid_uid}"
                )

        print("\n🎉 تمام يا بطل، الخمس كروت اتخزنوا واتربطوا بنجاح في Filess!")
    except Exception as e:
        db.rollback()
        print(f"❌ حصل خطأ: {e}")
        raise
    finally:
        db.close()


if __name__ == "__main__":
    main()