"""
seed_demo.py - fills the database with demo data for your video/viva.
Run ONCE after the app has created the DB:   python seed_demo.py
All demo accounts use the password:  pass123
"""
from datetime import date, time, timedelta
from app import app, init_db
from models import (db, User, ExaminerProfile, StudentProfile, Course, Exam, Rubric,
                    Slot, Booking, Evaluation, RubricScore)


def make_user(name, email, role, status="active", extra=None):
    u = User(name=name, email=email, role=role, status=status)
    u.set_password("pass123")
    db.session.add(u)
    db.session.flush()                     # gives u.id
    if role == "examiner":
        db.session.add(ExaminerProfile(user_id=u.id, department=extra, contact="9000000000"))
    else:
        db.session.add(StudentProfile(user_id=u.id, roll_no=extra, contact="9111111111"))
    return u


def make_slot(exam, examiner, day, start, end, capacity, taken=0, status="Available"):
    s = Slot(exam_id=exam.id, examiner_id=examiner.id, date=day, start_time=start, end_time=end,
             capacity=capacity, available_seats=capacity - taken, status=status)
    db.session.add(s)
    db.session.flush()
    return s


def evaluate(booking, examiner, marks_by_rubric, remarks):
    ev = Evaluation(booking_id=booking.id, examiner_id=examiner.id,
                    total_marks=sum(m for _, m in marks_by_rubric), remarks=remarks)
    ev.scores = [RubricScore(rubric_id=r.id, marks=m) for r, m in marks_by_rubric]
    db.session.add(ev)


with app.app_context():
    init_db()
    if Course.query.filter_by(code="CS101").first():
        print("Demo data already exists. Nothing to do.")
        raise SystemExit

    today = date.today()
    c1 = Course(code="CS101", name="Python Programming", description="Intro to Python", status="active")
    c2 = Course(code="DB201", name="Database Systems", description="SQL and design", status="active")
    db.session.add_all([c1, c2])

    ex1 = make_user("Dr. Anita Rao", "anita@emp.com", "examiner", extra="Computer Science")
    ex2 = make_user("Dr. Vikram Shah", "vikram@emp.com", "examiner", extra="Information Technology")
    make_user("Dr. Meera Iyer", "meera@emp.com", "examiner", status="pending", extra="Mathematics")  # to demo approval
    s1 = make_user("Aarav Kumar", "aarav@emp.com", "student", extra="21CS001")
    s2 = make_user("Diya Menon", "diya@emp.com", "student", extra="21CS002")
    s3 = make_user("Kabir Singh", "kabir@emp.com", "student", extra="21CS003")

    # ---- Exam A: live, booking is open ----
    a = Exam(course_id=c1.id, name="Python Viva", exam_type="Viva", duration_minutes=15, max_marks=50,
             slot_creation_start=today - timedelta(days=5), slot_creation_end=today + timedelta(days=2),
             booking_start=today - timedelta(days=2), booking_end=today + timedelta(days=7), status="Booking Open")
    db.session.add(a)
    db.session.flush()
    db.session.add_all([Rubric(exam_id=a.id, criterion="Concepts", max_marks=20, weightage=40, description="Core ideas"),
                        Rubric(exam_id=a.id, criterion="Coding", max_marks=20, weightage=40, description="Live coding"),
                        Rubric(exam_id=a.id, criterion="Communication", max_marks=10, weightage=20, description="Clarity")])
    a.examiners = [ex1, ex2]
    sl1 = make_slot(a, ex1, today + timedelta(days=1), time(10, 0), time(12, 0), 3, taken=2)
    make_slot(a, ex1, today + timedelta(days=2), time(14, 0), time(16, 0), 2)
    make_slot(a, ex2, today + timedelta(days=1), time(11, 0), time(13, 0), 2)
    db.session.add_all([Booking(student_id=s1.id, slot_id=sl1.id, exam_id=a.id),
                        Booking(student_id=s2.id, slot_id=sl1.id, exam_id=a.id)])

    # ---- Exam B: finished, evaluated, results published ----
    b = Exam(course_id=c2.id, name="SQL Practical", exam_type="Practical", duration_minutes=30, max_marks=40,
             slot_creation_start=today - timedelta(days=20), slot_creation_end=today - timedelta(days=15),
             booking_start=today - timedelta(days=14), booking_end=today - timedelta(days=10),
             status="Completed", results_published=True)
    db.session.add(b)
    db.session.flush()
    rq = Rubric(exam_id=b.id, criterion="Queries", max_marks=25, weightage=62.5, description="Correct SQL")
    rd = Rubric(exam_id=b.id, criterion="Design", max_marks=15, weightage=37.5, description="Schema design")
    db.session.add_all([rq, rd])
    b.examiners = [ex1]
    sl_old = make_slot(b, ex1, today - timedelta(days=7), time(10, 0), time(12, 0), 2, taken=2, status="Completed")
    bk1 = Booking(student_id=s3.id, slot_id=sl_old.id, exam_id=b.id, status="Completed")
    bk2 = Booking(student_id=s1.id, slot_id=sl_old.id, exam_id=b.id, status="Completed")
    db.session.add_all([bk1, bk2])
    db.session.flush()
    evaluate(bk1, ex1, [(rq, 22), (rd, 10)], "Good queries, work on normalisation.")
    evaluate(bk2, ex1, [(rq, 18), (rd, 12)], "Solid design. Practise joins.")

    db.session.commit()
    print("Demo data created. Logins (password pass123 for all):")
    print("  admin@emp.com / admin123   |  anita@emp.com, vikram@emp.com (examiners)")
    print("  aarav@emp.com, diya@emp.com, kabir@emp.com (students)  |  meera@emp.com is pending approval")
