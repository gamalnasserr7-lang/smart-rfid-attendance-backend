from sqlalchemy import text
from sqlalchemy.orm import sessionmaker

import models
from database import engine
from security import hash_password


def _is_already_hashed(value: str | None) -> bool:
    """التأكد إن الباسورد متشفّر بالفعل بصيغة salt$hash عشان منشفروش مرتين"""
    if not value or "$" not in value:
        return False
    salt, digest = value.split("$", 1)
    try:
        bytes.fromhex(salt)
        bytes.fromhex(digest)
        return len(salt) == 32 and len(digest) == 64
    except ValueError:
        return False


def run_migration():
    # 1. إنشاء الجداول الجديدة فقط (ta_assignments و audit_logs) بدون المساس بالبيانات القديمة
    models.Base.metadata.create_all(bind=engine)
    print("✅ 1. تم التأكد من وجود كل الجداول (بما فيها ta_assignments و audit_logs).")

    # 2. تشفير أي باسورد قديم لسه مكتوب plain text في جدول users (بند 21)
    Session = sessionmaker(bind=engine)
    db = Session()
    try:
        users = db.query(models.User).all()
        fixed_count = 0
        for u in users:
            if not _is_already_hashed(u.password):
                u.password = hash_password(u.password)
                fixed_count += 1
        if fixed_count:
            db.commit()
        print(f"✅ 2. تم فحص {len(users)} حساب — تم تشفير {fixed_count} باسورد غير مشفر.")
    finally:
        db.close()

    # 3. إضافة قيد عدم التكرار (Unique) على devices.api_key في MySQL (بند 7)
    try:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE devices ADD UNIQUE INDEX uq_devices_api_key (api_key)"))
        print("✅ 3. تم إضافة قيد Unique على devices.api_key.")
    except Exception as e:
        msg = str(e).lower()
        if "duplicate key name" in msg or "already exists" in msg:
            print("✅ 3. قيد Unique على devices.api_key موجود بالفعل.")
        elif "duplicate entry" in msg:
            print("⚠️ 3. فيه جهازين حالياً في الداتابيز عندهم نفس api_key — لازم تغيّر واحد فيهم الأول.")
        else:
            print(f"⚠️ 3. ملاحظة على devices.api_key: {e}")

    print("\n🎉 تحديث الداتابيز خلص بنجاح!")


if __name__ == "__main__":
    run_migration()