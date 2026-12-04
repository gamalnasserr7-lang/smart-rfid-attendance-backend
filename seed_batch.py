try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

import models
from database import get_db

COURSES = [
    ("ELEC101", "Electronics"),
    ("ECIR102", "Electronic Circuits"),
    ("INST103", "Measuring Instruments"),
    ("MATH104", "Mathematics"),
    ("LAB105", "Laboratory"),
    ("PROG106", "Programming"),
]

LECTURERS = [
    ("Dr. Khairy", "dr.khairy@uni.edu", ["ELEC101", "MATH104"]),
    ("Dr. Fawzy El-Refai", "dr.fawzy@uni.edu", ["ECIR102"]),
    ("Dr. Gamal Tharwat", "dr.gamal@uni.edu", ["INST103"]),
    ("Eng. Hozaifa", "eng.hozaifa@uni.edu", ["LAB105"]),
    ("Dr. Abdelfattah El-Sharkawy", "dr.abdelfattah@uni.edu", ["PROG106"]),
]

# (student_code, seat_number, full_name)
STUDENTS = [
    # Sheet 1 of 3 (1 - 38)
    ("20250633", "101041", "Abdelrahman Mohamed Abdo Asran"),
    ("20251285", "401001", "Ibrahim Hassan Ahmed Ahmed Yehia"),
    ("20250761", "401002", "Ibrahim Magdy Ibrahim Mohamed Ibrahim"),
    ("20251295", "401003", "Ibrahim Mahmoud Abdelmaksoud Mahmoud"),
    ("20250154", "401004", "Ibrahim Hany Abdelghafour Ibrahim"),
    ("20250694", "401005", "Abo Bakr Mahmoud Abdelrazek Omar"),
    ("20250069", "401006", "Oby Medhat Mohamed Raafat Mohamed Zaghloul"),
    ("20250397", "401007", "Ahmed Gamal Ibrahim Abdelhamid Hasabo"),
    ("20250422", "401008", "Ahmed Sameh El-Sayed Attia Mohamed"),
    ("20250635", "401009", "Ahmed Abdelsamad Mohamed Amin Hussein"),
    ("20250574", "401010", "Ahmed Abdelmawla Mohamed Khairy"),
    ("20250786", "401011", "Ahmed Mohamed El-Taher Mohamed"),
    ("20250046", "401012", "Ahmed Mohamed Afifi Abdelfattah Afifi"),
    ("20250053", "401013", "Ahmed Medhat Fathy Hamed Mahmoud"),
    ("20250699", "401014", "Ahmed Mostafa Mahmoud Ahmed"),
    ("20250244", "401015", "Osama Shaaban Abdellah El-Sayed Eid"),
    ("20250675", "401016", "Osama Ali Abdelrahman Ali Mohamed"),
    ("20250778", "401017", "Islam Ahmed Abdelazim Boraey"),
    ("20250390", "401018", "El-Hassan Magdy Abo El-Ezz Wahba"),
    ("20251347", "401019", "El-Sawy Abdellatif El-Sawy"),
    ("20250088", "401020", "Anas Hussein Sayed Megahed Hassan"),
    ("20250236", "401021", "Tag El-Islam Mohamed Hamed Ismail"),
    ("20250435", "401022", "Gamal Nasser Gamal Gomaa El-Sayed Aliwa"),
    ("20250521", "401023", "Gomaa Mohamed Gomaa Abo Zaid"),
    ("20250196", "401024", "Reda Mosaad Shaaban El-Zanaty"),
    ("20251272", "401025", "Ziad Khamis Mokhtar Mohamed El-Sharkasy"),
    ("20250055", "401026", "Ziad Abdelrazek Abdelmotamed Saad"),
    ("20250597", "401027", "Ziad Alaa Abo El-Fotouh Mohamed El-Mesiry"),
    ("20250680", "401028", "Ziad Eid Abdeltawab Abdallah"),
    ("20251281", "401029", "Saeed Ibrahim Mohamed El-Shahat Ibrahim"),
    ("20250687", "401030", "Sayed Abdelfattah Sayed Abdeltawab"),
    ("20250056", "401031", "Sayed Yehia Sayed Abdelrahim Mohamed"),
    ("20250631", "401032", "Salah El-Din Ahmed Zaki Darwish"),
    ("20250326", "401033", "Tarek Mohamed El-Sayed Eid Youssef Fouda"),
    ("20250700", "401034", "Abdelhamid Taha Ahmed Taha Mahmoud"),
    ("20250144", "401035", "Abdelrahman Ahmed Mohamed Hamed"),
    ("20250593", "401036", "Abdelrahman Saad Saeed Ibrahim Morsy"),
    ("20250405", "401037", "Abdelrahman Adel Mahmoud Ahmed Mostafa"),

    # Sheet 2 of 3 (39 - 76)
    ("20250510", "401038", "Abdelrahman Mohamed Ahmed Ali Mohamed"),
    ("20250200", "401040", "Abdelrahman Mohamed Abdelshakour Ali"),
    ("20250003", "401041", "Abdelrahman Mohamed Abdelshakour Mostafa"),
    ("20250376", "401043", "Abdelrahman Walid Taha Taha El-Ashqar"),
    ("20250486", "401044", "Abdelaziz Hany Abdelaziz Ibrahim"),
    ("20250212", "401045", "Abdallah Ahmed Faragallah El-Khayat"),
    ("20250017", "401046", "Abdallah Soliman Oda Ali Mohamed"),
    ("20252000", "401047", "Abdallah Sayed Galal Mahran"),
    ("20251359", "401048", "Abdallah Abdelkarim Mostafa Mohamed"),
    ("20250283", "401049", "Abdallah Awad Hassan Mahmoud Metwally"),
    ("20250005", "401050", "Abdallah Mohamed Gomaa Hassan Ali"),
    ("20250714", "401051", "Abdallah Mohamed Haseeb Soliman Mohamed"),
    ("20250772", "401052", "Abdallah Nabil Ali Abdelaal"),
    ("20250488", "401053", "Abdelwahed Mohamed Gomaa Abdelmagid"),
    ("20250013", "401054", "Adnan Ahmed Abdelsalam Ramadan Hawash"),
    ("20250197", "401055", "Ali Abdelkhalek Ali Matar"),
    ("20250014", "401056", "Ammar Ahmed Abdelsalam Ramadan Hawash"),
    ("20250418", "401057", "Ammar Saber Helal Abdelaziz Ammar"),
    ("20250515", "401058", "Omar El-Shahat El-Sayed Saber Mohamed"),
    ("20250791", "401059", "Omar Hamdy Taqy Abdelaal Moawad"),
    ("20250208", "401060", "Omar Ramadan Mohamed Ahmed El-Saba"),
    ("20250388", "401061", "Omar Mohamed Hamdy Mahmoud El-Sonbaty"),
    ("20250049", "401062", "Omar Mohamed Kamel Abo El-Ela Abo El-Ela"),
    ("20250027", "401063", "Omar Mahmoud Mohamed Morshedy El-Baghdady"),
    ("20250229", "401064", "Omar Yasser El-Ansary Abdelmagid"),
    ("20250298", "401065", "Omar Yasser Mohamed El-Metbouly Samaha"),
    ("20250141", "401066", "Amr Ahmed Ali Bayoumy Azab"),
    ("20250649", "401067", "Omair Mostafa Fathy Mohamed Shedid"),
    ("20250201", "401068", "Fathy Atef Fathy Aziza"),
    ("20251355", "401069", "Mazen Ahmed El-Sayed Abdelhamid"),
    ("20250632", "401070", "Mohamed Ibrahim Ahmed Abdeltawab Ibrahim"),
    ("20250252", "401071", "Mohamed Abo El-Seoud Ahmed Saad Ahmed"),
    ("20250224", "401072", "Mohamed Ahmed Gharib Ahmed Mohamed"),
    ("20250359", "401073", "Mohamed Ahmed Mohamed El-Metwally Mohamed"),
    ("20250664", "401074", "Mohamed Ismail Ghanem Ismail Mohamed"),
    ("20250660", "401075", "Mohamed Ashraf Ramadan Hosny Sayed"),
    ("20250163", "401076", "Mohamed El-Khattaby Soliman Abdelkhalek"),
    ("20250063", "401077", "Mohamed Ayman Fayez Kamal Atallah"),

    # Sheet 3 of 3 (77 - 108)
    ("20250073", "401078", "Mohamed Hossam Mohamed Amin Ahmed El-Omary"),
    ("20250320", "401079", "Mohamed Rady Hamdy El-Sayed Erfan"),
    ("20251270", "401080", "Mohamed Ramadan Rezk Fotouh Hegazy"),
    ("20250072", "401081", "Mohamed Saher Mohamed Saber Morsy"),
    ("20250661", "401082", "Mohamed Atef Tawhid Abdeltawab"),
    ("20250081", "401083", "Mohamed Essam Mohamed El-Sayed Abdelfattah"),
    ("20250744", "401084", "Mohamed Emad Hashem Abdellatif Gad"),
    ("20250125", "401085", "Mohamed Fayez Ali Abdellatif El-Ezbawy"),
    ("20250006", "401086", "Mohamed Mohamed El-Hosseiny Ahmed Soliman"),
    ("20250067", "401087", "Mohamed Wahid Ahmed Abo El-Fotouh"),
    ("20250576", "401088", "Mahmoud Ahmed Shaker Ahmed Saeed"),
    ("20250301", "401089", "Mahmoud El-Shahat Mohamed Ahmed El-Baqqal"),
    ("20250599", "401090", "Marwan Sameh Ibrahim Ahmed Abdelsalam"),
    ("20250112", "401091", "Mostafa Rabie Mahmoud Hussein Aliwa"),
    ("20250304", "401092", "Mostafa Reda Hamed Radwan Ahmed"),
    ("20251278", "401093", "Moaz Ahmed Abdelfattah Ismail"),
    ("20250028", "401094", "Moamen Shady Atef El-Sayed"),
    ("20250524", "401095", "Nagah Khaled Nagah Seddik Hassan"),
    ("20250566", "401096", "Yamen Adel Nabil El-Shabasy"),
    ("20250068", "401097", "Yassin Khaled Mahgoub Mohamed"),
    ("20250023", "401098", "Youssef Ayman Mahmoud Awadallah Mekky"),
    ("20250280", "401099", "Youssef Khaled Abdelmonem Attia Mohamed"),
    ("20250363", "401100", "Youssef Mohamed Mohamed Ahmed Mohamed"),
    ("20241333", "401113", "Ahmed Saber Mahmoud Hassanein"),
    ("20241816", "401114", "Ziad Nasser Ragab Mohamed"),
    ("20241007", "401115", "Abdallah Mohamed Nabawy Abdelfattah Ibrahim"),
    ("20231067", "401116", "Abdelwahab Mamdouh Abdelwahab"),
    ("20241571", "401117", "Moaz Mohamed Fathy Mohamed El-Khamry"),
    ("20231388", "401118", "Moaz Mostafa Abdelazim Mostafa"),
    ("20251302", "401119", "Youssef Abdelmonem Abdelkarim Hassan"),
    ("20250734", "401120", "Abdelrahman Mohamed Hassan Bassiouny"),
    ("20231546", "701095", "Abdelmalek Mohamed Saad El-Din Abdelzaher"),

    # Sheet 1 of 1 (1 - 15)
    ("20242111", "301046", "Salah El-Din Mohamed Mohamed El-Showaina"),
    ("20242113", "301050", "Hamdan Farid Mohamed Rashed Mothanna"),
    ("202051415", "401101", "Ahmed Abbas Othman Mohamed"),
    ("202051388", "401102", "Abdelrahman Mamdouh Ragheb El-Dalou"),
    ("20251369", "401103", "Abdelfattah Mounir Abdelfattah Rayan"),
    ("20251391", "401104", "Omar Malek Mostafa Abo Marouf"),
    ("20251365", "401105", "Mohamed Ahmed Ali Nasr"),
    ("202051409", "401106", "Mohamed Ali Ismail Hamed"),
    ("202051417", "401107", "Mohamed Karamallah Mohamed Hassan Mekky"),
    ("202051380", "401108", "Mohamed Nahed Mostafa Kollab"),
    ("20251377", "401109", "Mozamel Osama Mohamed El-Hussein"),
    ("202051406", "401110", "Mostafa Essam Babiker Hamed"),
    ("20251334", "401111", "Mosaab Abdelkader Abdallah Mohamed Nour"),
    ("20242086", "401112", "Yasser El-Hassan Mohamed Hamouda"),
    ("20242119", "401121", "Ahmed Salah Ahmed Mohamed"),
]

import time
from sqlalchemy.exc import OperationalError
import database

def run_stage(name, fn):
    for attempt in range(1, 5):
        db = next(get_db())
        try:
            res = fn(db)
            db.commit()
            print(f"[OK] {name}")
            return res
        except OperationalError:
            db.rollback()
            print(f"[Retry {attempt}/4] {name}: reconnecting to MySQL...")
            if hasattr(database, "engine"):
                database.engine.dispose()
            time.sleep(2)
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()
    raise RuntimeError(f"Failed stage: {name}")

def get_pwd_info(db):
    admin = db.query(models.User).filter_by(email="admin@uni.edu").first()
    if not admin:
        raise RuntimeError("admin@uni.edu not found")
    pwd_col = next(c for c in ("password_hash", "hashed_password", "password") if hasattr(models.User, c))
    return pwd_col, getattr(admin, pwd_col)

pwd_col, default_pwd_hash = run_stage("Load admin hash", get_pwd_info)

def stage_courses(db):
    existing = {c.course_code for c in db.query(models.Course).all()}
    new_objs = [models.Course(course_code=code, course_name=name) for code, name in COURSES if code not in existing]
    if new_objs:
        db.add_all(new_objs)

run_stage("Courses", stage_courses)

def stage_lecturers(db):
    user_map = {u.email: u for u in db.query(models.User).all()}
    new_users = [
        models.User(full_name=fn, email=em, role="lecturer", **{pwd_col: default_pwd_hash})
        for fn, em, _ in LECTURERS if em not in user_map
    ]
    if new_users:
        db.add_all(new_users)
        db.flush()
        user_map = {u.email: u for u in db.query(models.User).all()}

    lec_by_uid = {l.user_id: l for l in db.query(models.Lecturer).all()}
    new_lecs = []
    for _, em, _ in LECTURERS:
        uid = user_map[em].id
        if uid not in lec_by_uid:
            kw = {"user_id": uid}
            if hasattr(models.Lecturer, "department"):
                kw["department"] = "Systems & Computers"
            new_lecs.append(models.Lecturer(**kw))
    if new_lecs:
        db.add_all(new_lecs)
        db.flush()
        lec_by_uid = {l.user_id: l for l in db.query(models.Lecturer).all()}

    course_map = {c.course_code: c.id for c in db.query(models.Course).all()}
    existing_links = {(x.lecturer_id, x.course_id) for x in db.query(models.LecturerCourse).all()}
    new_links = []
    for _, em, codes in LECTURERS:
        lid = lec_by_uid[user_map[em].id].id
        for code in codes:
            cid = course_map[code]
            if (lid, cid) not in existing_links:
                new_links.append(models.LecturerCourse(lecturer_id=lid, course_id=cid))
                existing_links.add((lid, cid))
    if new_links:
        db.add_all(new_links)

run_stage("Lecturers & Assignments", stage_lecturers)

def stage_student_users(chunk):
    def _fn(db):
        existing_emails = {em for (em,) in db.query(models.User.email).all()}
        new_users = []
        for code, _, full_name in chunk:
            em = f"{code}@uni.edu"
            if em not in existing_emails:
                new_users.append(models.User(full_name=full_name, email=em, role="student", **{pwd_col: default_pwd_hash}))
                existing_emails.add(em)
        if new_users:
            db.add_all(new_users)
    return _fn

for i in range(0, len(STUDENTS), 40):
    run_stage(f"Student Users {i+1}-{min(i+40, len(STUDENTS))}", stage_student_users(STUDENTS[i:i+40]))

def stage_students(chunk):
    def _fn(db):
        user_map = {em: uid for uid, em in db.query(models.User.id, models.User.email).all()}
        existing_codes = {sc for (sc,) in db.query(models.Student.student_code).all()}
        new_stus = []
        for code, seat, _ in chunk:
            if code not in existing_codes:
                new_stus.append(models.Student(user_id=user_map[f"{code}@uni.edu"], student_code=code, rfid_uid=f"RFID_{seat}"))
                existing_codes.add(code)
        if new_stus:
            db.add_all(new_stus)
    return _fn

for i in range(0, len(STUDENTS), 40):
    run_stage(f"Students {i+1}-{min(i+40, len(STUDENTS))}", stage_students(STUDENTS[i:i+40]))

def get_missing_enrollments(db):
    course_ids = [c.id for c in db.query(models.Course).filter(models.Course.course_code.in_([x[0] for x in COURSES])).all()]
    stu_codes = [s[0] for s in STUDENTS]
    stu_ids = [s.id for s in db.query(models.Student).filter(models.Student.student_code.in_(stu_codes)).all()]
    existing = {(sid, cid) for sid, cid in db.query(models.CourseEnrollment.student_id, models.CourseEnrollment.course_id).all()}
    return [(sid, cid) for sid in stu_ids for cid in course_ids if (sid, cid) not in existing]

missing_enrolls = run_stage("Calculate Enrollments", get_missing_enrollments)

def stage_enrolls(chunk):
    def _fn(db):
        existing = {(sid, cid) for sid, cid in db.query(models.CourseEnrollment.student_id, models.CourseEnrollment.course_id).all()}
        new_objs = [models.CourseEnrollment(student_id=sid, course_id=cid) for sid, cid in chunk if (sid, cid) not in existing]
        if new_objs:
            db.add_all(new_objs)
    return _fn

for i in range(0, len(missing_enrolls), 150):
    run_stage(f"Enrollments {i+1}-{min(i+150, len(missing_enrolls))}", stage_enrolls(missing_enrolls[i:i+150]))

def stage_summary(db):
    print(
        f"\nSeeding completed successfully!\n"
        f"DB Totals -> Courses: {db.query(models.Course).count()} | "
        f"Lecturers: {db.query(models.Lecturer).count()} | "
        f"Students: {db.query(models.Student).count()} | "
        f"Enrollments: {db.query(models.CourseEnrollment).count()}"
    )

run_stage("Summary", stage_summary)
