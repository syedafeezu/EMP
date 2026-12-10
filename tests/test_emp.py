"""
Automated pytest suite for the Examination Management Portal (EMP).
Uses a fresh temporary SQLite database per test and relative dates around date.today().
"""
import os
import sys
from datetime import date, time, timedelta
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from app import app, db, init_db
from models import (
    User, ExaminerProfile, StudentProfile, Course, Exam,
    Rubric, Slot, Booking, Evaluation, RubricScore,
)
from rules import book_slot, cancel_booking, reschedule_booking


@pytest.fixture
def client(tmp_path):
    db_file = tmp_path / "test_emp.db"
    uri = f"sqlite:///{db_file}"
    app.config["TESTING"] = True
    app.config["SQLALCHEMY_DATABASE_URI"] = uri

    # Flask-SQLAlchemy binds the engine at init_app() time, so swap the engine per test
    db._app_engines[app][None].dispose()
    db._app_engines[app][None] = db._make_engine(None, {"url": uri}, app)

    with app.app_context():
        init_db()

    yield app.test_client()

    with app.app_context():
        db.session.remove()


def login(client, email, password):
    return client.post("/login", data={"email": email, "password": password}, follow_redirects=False)


def logout(client):
    return client.get("/logout", follow_redirects=False)


def make_user(name, email, role, password="pass123", status="active", extra=None):
    u = User(name=name, email=email, role=role, status=status)
    u.set_password(password)
    db.session.add(u)
    db.session.flush()
    if role == "examiner":
        db.session.add(ExaminerProfile(user_id=u.id, department=extra or "CS", contact="9000000000"))
    elif role == "student":
        db.session.add(StudentProfile(user_id=u.id, roll_no=extra, contact="9111111111"))
    db.session.commit()
    return u


def make_course(code="CS101", name="Algorithms", status="active"):
    c = Course(code=code, name=name, description="Desc", status=status)
    db.session.add(c)
    db.session.commit()
    return c


def make_exam(course, name="Midterm Viva", exam_type="Viva", duration=30, max_marks=50,
              status="Draft", examiners=None, rubrics=None,
              sc_start=None, sc_end=None, bk_start=None, bk_end=None):
    today = date.today()
    e = Exam(
        course_id=course.id,
        name=name,
        exam_type=exam_type,
        duration_minutes=duration,
        max_marks=max_marks,
        slot_creation_start=sc_start or (today - timedelta(days=2)),
        slot_creation_end=sc_end or (today + timedelta(days=2)),
        booking_start=bk_start or (today - timedelta(days=1)),
        booking_end=bk_end or (today + timedelta(days=5)),
        status=status,
    )
    db.session.add(e)
    db.session.flush()
    if examiners:
        e.examiners = examiners
    if rubrics is None:
        db.session.add_all([
            Rubric(exam_id=e.id, criterion="Concepts", max_marks=30, weightage=60, description="Core"),
            Rubric(exam_id=e.id, criterion="Coding", max_marks=20, weightage=40, description="Code"),
        ])
    else:
        for crit, mm in rubrics:
            db.session.add(Rubric(exam_id=e.id, criterion=crit, max_marks=mm, weightage=0, description=""))
    db.session.commit()
    return e


def make_slot(exam, examiner, day=None, start=time(10, 0), end=time(11, 0), capacity=2, status="Available"):
    s = Slot(
        exam_id=exam.id,
        examiner_id=examiner.id,
        date=day or (date.today() + timedelta(days=1)),
        start_time=start,
        end_time=end,
        capacity=capacity,
        available_seats=capacity,
        status=status,
    )
    db.session.add(s)
    db.session.commit()
    return s


# ====================================================================
# 1. AUTH & ACCESS
# ====================================================================

def test_student_register_and_login(client):
    resp = client.post("/register/student", data={
        "name": "Alice Student",
        "email": "alice@emp.com",
        "extra": "22CS01",
        "contact": "9999999999",
        "password": "secret123",
        "confirm": "secret123",
    }, follow_redirects=False)
    assert resp.status_code == 302
    assert "/login" in resp.headers["Location"]

    resp = login(client, "alice@emp.com", "secret123")
    assert resp.status_code == 302
    assert "/student/" in resp.headers["Location"]
    assert client.get("/student/").status_code == 200


def test_examiner_register_pending_approval_and_deactivation(client):
    resp = client.post("/register/examiner", data={
        "name": "Dr. Bob",
        "email": "bob@emp.com",
        "extra": "Physics",
        "contact": "8888888888",
        "password": "secret123",
        "confirm": "secret123",
    }, follow_redirects=True)
    assert resp.status_code == 200
    assert b"after the Admin approves" in resp.data

    # Blocked while pending
    r = login(client, "bob@emp.com", "secret123")
    assert r.status_code == 200
    assert b"awaiting Admin approval" in r.data
    assert client.get("/examiner/").status_code == 302  # not logged in

    with app.app_context():
        bob = User.query.filter_by(email="bob@emp.com").first()
        bob_id = bob.id

    # Admin approves
    login(client, "admin@emp.com", "admin123")
    r = client.post(f"/admin/examiners/{bob_id}/approve", follow_redirects=True)
    assert r.status_code == 200
    assert b"active" in r.data
    logout(client)

    # Now examiner can log in
    ex_client = app.test_client()
    r = login(ex_client, "bob@emp.com", "secret123")
    assert r.status_code == 302
    assert "/examiner/" in r.headers["Location"]
    assert ex_client.get("/examiner/").status_code == 200

    # Admin deactivates mid-session
    login(client, "admin@emp.com", "admin123")
    r = client.post(f"/admin/examiners/{bob_id}/deactivate", follow_redirects=True)
    assert r.status_code == 200

    # Examiner is kicked out mid-session on next request
    r = ex_client.get("/examiner/", follow_redirects=False)
    assert r.status_code == 302
    assert "/login" in r.headers["Location"]
    r2 = ex_client.get("/examiner/slots", follow_redirects=False)
    assert r2.status_code == 302
    assert "/login" in r2.headers["Location"]

    # Subsequent login is blocked
    r3 = login(ex_client, "bob@emp.com", "secret123")
    assert r3.status_code == 200
    assert b"deactivated" in r3.data


def test_register_validation_and_admin_404(client):
    assert client.get("/register/admin").status_code == 404
    assert client.post("/register/admin", data={"name": "X"}).status_code == 404

    # Short password
    r = client.post("/register/student", data={
        "name": "A", "email": "a@emp.com", "password": "123", "confirm": "123"
    })
    assert b"at least 6 characters" in r.data

    # Mismatched passwords
    r = client.post("/register/student", data={
        "name": "A", "email": "a@emp.com", "password": "password1", "confirm": "password2"
    })
    assert b"do not match" in r.data

    # Valid registration then duplicate email
    client.post("/register/student", data={
        "name": "A", "email": "a@emp.com", "password": "password1", "confirm": "password1"
    })
    r = client.post("/register/student", data={
        "name": "B", "email": "a@emp.com", "password": "password1", "confirm": "password1"
    })
    assert b"already registered" in r.data


def test_role_access_control_and_anonymous_redirect(client):
    with app.app_context():
        make_user("Ex", "ex@emp.com", "examiner")
        make_user("St", "st@emp.com", "student", extra="S01")

    # Anonymous redirected to /login
    for url in ["/admin/", "/admin/courses", "/examiner/", "/examiner/slots", "/student/", "/student/bookings"]:
        r = client.get(url, follow_redirects=False)
        assert r.status_code == 302
        assert "/login" in r.headers["Location"]

    # Admin gets 403 on examiner and student URLs
    login(client, "admin@emp.com", "admin123")
    assert client.get("/examiner/").status_code == 403
    assert client.get("/student/").status_code == 403
    logout(client)

    # Examiner gets 403 on admin and student URLs
    login(client, "ex@emp.com", "pass123")
    assert client.get("/admin/").status_code == 403
    assert client.get("/student/").status_code == 403
    logout(client)

    # Student gets 403 on admin and examiner URLs
    login(client, "st@emp.com", "pass123")
    assert client.get("/admin/").status_code == 403
    assert client.get("/examiner/").status_code == 403


# ====================================================================
# 2. ADMIN
# ====================================================================

def test_admin_course_crud_and_delete_guard(client):
    login(client, "admin@emp.com", "admin123")

    # Create
    r = client.post("/admin/courses/new", data={
        "code": "cs101", "name": "Intro CS", "description": "Basics", "status": "active"
    }, follow_redirects=True)
    assert r.status_code == 200
    assert b"CS101" in r.data

    # Duplicate code rejected
    r = client.post("/admin/courses/new", data={
        "code": "CS101", "name": "Other", "description": "", "status": "active"
    }, follow_redirects=True)
    assert b"already uses that code" in r.data

    with app.app_context():
        c = Course.query.filter_by(code="CS101").first()
        cid = c.id

    # Edit
    r = client.post(f"/admin/courses/{cid}/edit", data={
        "code": "CS102", "name": "Intro CS Updated", "description": "Updated", "status": "active"
    }, follow_redirects=True)
    assert b"CS102" in r.data
    assert b"Intro CS Updated" in r.data

    # Course with exam cannot be deleted
    with app.app_context():
        c = db.session.get(Course, cid)
        make_exam(c)

    r = client.post(f"/admin/courses/{cid}/delete", follow_redirects=True)
    assert b"has examinations" in r.data
    with app.app_context():
        assert db.session.get(Course, cid) is not None

    # Course without exams can be deleted
    r = client.post("/admin/courses/new", data={
        "code": "TEMP1", "name": "Temp Course", "description": "", "status": "active"
    }, follow_redirects=True)
    with app.app_context():
        temp_id = Course.query.filter_by(code="TEMP1").first().id
    r = client.post(f"/admin/courses/{temp_id}/delete", follow_redirects=True)
    assert b"Course deleted" in r.data
    with app.app_context():
        assert db.session.get(Course, temp_id) is None


def test_admin_exam_dates_delete_rubrics_draft_and_unassign(client):
    with app.app_context():
        c = make_course()
        ex = make_user("Ex One", "ex1@emp.com", "examiner")
        cid, ex_id = c.id, ex.id

    login(client, "admin@emp.com", "admin123")
    today = date.today()

    # Bad dates rejected (slot_creation_end < slot_creation_start)
    r = client.post("/admin/exams/new", data={
        "course_id": cid, "name": "E1", "exam_type": "Viva",
        "duration_minutes": "20", "max_marks": "50",
        "slot_creation_start": str(today + timedelta(days=5)),
        "slot_creation_end": str(today + timedelta(days=2)),
        "booking_start": str(today + timedelta(days=6)),
        "booking_end": str(today + timedelta(days=8)),
    })
    assert b"Slot creation end date must not be before" in r.data

    # Bad dates rejected (booking_end < booking_start)
    r = client.post("/admin/exams/new", data={
        "course_id": cid, "name": "E1", "exam_type": "Viva",
        "duration_minutes": "20", "max_marks": "50",
        "slot_creation_start": str(today),
        "slot_creation_end": str(today + timedelta(days=2)),
        "booking_start": str(today + timedelta(days=5)),
        "booking_end": str(today + timedelta(days=3)),
    })
    assert b"Booking end date must not be before" in r.data

    # Bad dates rejected (booking_start < slot_creation_start)
    r = client.post("/admin/exams/new", data={
        "course_id": cid, "name": "E1", "exam_type": "Viva",
        "duration_minutes": "20", "max_marks": "50",
        "slot_creation_start": str(today + timedelta(days=2)),
        "slot_creation_end": str(today + timedelta(days=5)),
        "booking_start": str(today),
        "booking_end": str(today + timedelta(days=6)),
    })
    assert b"Booking cannot start before slot creation starts" in r.data

    # Valid exam creation
    r = client.post("/admin/exams/new", data={
        "course_id": cid, "name": "E1", "exam_type": "Viva",
        "duration_minutes": "20", "max_marks": "50",
        "slot_creation_start": str(today - timedelta(days=1)),
        "slot_creation_end": str(today + timedelta(days=2)),
        "booking_start": str(today),
        "booking_end": str(today + timedelta(days=5)),
    }, follow_redirects=False)
    assert r.status_code == 302
    with app.app_context():
        eid = Exam.query.filter_by(name="E1").first().id

    # Edit exam with bad dates rejected
    r = client.post(f"/admin/exams/{eid}/edit", data={
        "course_id": cid, "name": "E1", "exam_type": "Viva",
        "duration_minutes": "20", "max_marks": "50",
        "slot_creation_start": str(today + timedelta(days=3)),
        "slot_creation_end": str(today + timedelta(days=1)),
        "booking_start": str(today + timedelta(days=4)),
        "booking_end": str(today + timedelta(days=5)),
    })
    assert b"Slot creation end date must not be before" in r.data

    # Leaving Draft refused when rubrics != max_marks
    r = client.post(f"/admin/exams/{eid}/status", data={"status": "Slot Creation"}, follow_redirects=True)
    assert b"Rubric marks must add up" in r.data

    # Add rubric 30, try adding 25 -> exceeds 50
    client.post(f"/admin/exams/{eid}/rubrics", data={
        "criterion": "Theory", "max_marks": "30", "weightage": "60", "description": "T"
    })
    r = client.post(f"/admin/exams/{eid}/rubrics", data={
        "criterion": "Code", "max_marks": "25", "weightage": "40", "description": "C"
    }, follow_redirects=True)
    assert b"above the exam maximum" in r.data

    # Add rubric 20 -> total 50
    client.post(f"/admin/exams/{eid}/rubrics", data={
        "criterion": "Code", "max_marks": "20", "weightage": "40", "description": "C"
    })

    # Still refused to leave Draft without examiner
    r = client.post(f"/admin/exams/{eid}/status", data={"status": "Slot Creation"}, follow_redirects=True)
    assert b"Assign at least one examiner" in r.data

    # Assign examiner, then leave Draft succeeds
    client.post(f"/admin/exams/{eid}/examiners", data={"examiner_ids": [str(ex_id)]})
    r = client.post(f"/admin/exams/{eid}/status", data={"status": "Slot Creation"}, follow_redirects=True)
    assert b"Status changed to Slot Creation" in r.data

    # Rubrics locked outside Draft (add and delete refused)
    r = client.post(f"/admin/exams/{eid}/rubrics", data={
        "criterion": "Extra", "max_marks": "1", "weightage": "0", "description": ""
    }, follow_redirects=True)
    assert b"only be changed while the exam is in Draft" in r.data
    with app.app_context():
        rid = Rubric.query.filter_by(exam_id=eid).first().id
    r = client.post(f"/admin/rubrics/{rid}/delete", follow_redirects=True)
    assert b"only be changed while the exam is in Draft" in r.data

    # Add a slot -> exam cannot be deleted AND examiner cannot be unassigned
    with app.app_context():
        e = db.session.get(Exam, eid)
        ex = db.session.get(User, ex_id)
        make_slot(e, ex)

    r = client.post(f"/admin/exams/{eid}/examiners", data={"examiner_ids": []}, follow_redirects=True)
    assert b"cannot be removed" in r.data
    r = client.post(f"/admin/exams/{eid}/delete", follow_redirects=True)
    assert b"already has slots" in r.data


def test_admin_rubric_delete_in_draft_and_exam_delete_without_slots(client):
    with app.app_context():
        c = make_course()
        e = make_exam(c, rubrics=[("Part A", 50)])
        eid = e.id
        rid = e.rubrics[0].id

    login(client, "admin@emp.com", "admin123")
    r = client.post(f"/admin/rubrics/{rid}/delete", follow_redirects=True)
    assert b"Rubric criterion removed" in r.data
    with app.app_context():
        assert db.session.get(Rubric, rid) is None

    r = client.post(f"/admin/exams/{eid}/delete", follow_redirects=True)
    assert b"Examination deleted" in r.data
    with app.app_context():
        assert db.session.get(Exam, eid) is None


def test_admin_dashboard_and_search(client):
    with app.app_context():
        c = make_course(code="DB101", name="Databases")
        ex = make_user("Dr. SearchEx", "searchex@emp.com", "examiner")
        make_user("Pending Ex", "pend@emp.com", "examiner", status="pending")
        st = make_user("Zara Student", "zara@emp.com", "student", extra="22DB01")
        st_noroll = make_user("NoRoll Student", "noroll@emp.com", "student", extra=None)
        e = make_exam(c, name="SQL Test", status="Booking Open", examiners=[ex])
        sl = make_slot(e, ex)
        bk = Booking(student_id=st.id, slot_id=sl.id, exam_id=e.id)
        db.session.add(bk)
        db.session.commit()
        st_id, ex_id, e_id, bk_id, nr_id = st.id, ex.id, e.id, bk.id, st_noroll.id

    login(client, "admin@emp.com", "admin123")
    dash = client.get("/admin/")
    assert dash.status_code == 200
    assert b"1 examiner(s) waiting for approval" in dash.data
    assert b"static/bootstrap.min.css" in dash.data
    assert b"cdn.jsdelivr.net" not in dash.data
    assert client.get("/static/bootstrap.min.css").status_code == 200
    # Verify exact dashboard counts: 1 course, 1 exam, 2 examiners, 2 students, 1 slot, 1 booking
    for count_val, label in [(1, b"Courses"), (1, b"Examinations"), (2, b"Examiners"),
                             (2, b"Students"), (1, b"Exam slots"), (1, b"Bookings")]:
        assert f'<div class="display-6">{count_val}</div><div class="text-muted">'.encode() + label in dash.data

    # Search all 4 types by name and numeric ID
    assert b"Zara Student" in client.get("/admin/search?type=students&q=Zara").data
    assert b"Zara Student" in client.get(f"/admin/search?type=students&q={st_id}").data
    assert b"Dr. SearchEx" in client.get("/admin/search?type=examiners&q=SearchEx").data
    assert b"Dr. SearchEx" in client.get(f"/admin/search?type=examiners&q={ex_id}").data
    assert b"SQL Test" in client.get("/admin/search?type=exams&q=SQL").data
    assert b"SQL Test" in client.get(f"/admin/search?type=exams&q={e_id}").data
    assert b"Zara Student" in client.get("/admin/search?type=bookings&q=SQL").data
    assert b"Zara Student" in client.get(f"/admin/search?type=bookings&q={bk_id}").data

    # Regression check: student with roll_no=None must not render literal "None"
    r_nr = client.get(f"/admin/search?type=students&q={nr_id}")
    assert b"NoRoll Student" in r_nr.data
    assert b">None<" not in r_nr.data

    # Regression check: editing an exam belonging to an inactive course keeps that course selectable
    with app.app_context():
        c_db = Course.query.filter_by(code="DB101").first()
        c_db.status = "inactive"
        db.session.commit()
    r_edit = client.get(f"/admin/exams/{e_id}/edit")
    assert b"DB101 - Databases" in r_edit.data


def test_admin_change_examiner_and_reschedule_and_publish(client):
    with app.app_context():
        c1 = make_course(code="C1", name="Course 1")
        c2 = make_course(code="C2", name="Course 2")
        ex1 = make_user("Ex A", "exa@emp.com", "examiner")
        ex2 = make_user("Ex B", "exb@emp.com", "examiner")
        st = make_user("Stu", "stu@emp.com", "student", extra="R1")
        st2 = make_user("Stu2", "stu2@emp.com", "student", extra="R2")

        e1 = make_exam(c1, name="Exam 1", status="Booking Open", examiners=[ex1, ex2])
        e2 = make_exam(c2, name="Exam 2", status="Booking Open", examiners=[ex1])

        day1 = date.today() + timedelta(days=1)
        day2 = date.today() + timedelta(days=2)
        s_a = make_slot(e1, ex1, day=day1, start=time(10, 0), end=time(11, 0), capacity=1)
        s_b = make_slot(e1, ex2, day=day1, start=time(12, 0), end=time(13, 0), capacity=1)
        # Overlap slot for ex2 at 10:30-11:30 on day1
        make_slot(e2, ex2, day=day1, start=time(10, 30), end=time(11, 30), capacity=2)
        # Other exam slot (cannot reschedule across exams)
        s_other = make_slot(e2, ex1, day=day2, start=time(10, 0), end=time(11, 0), capacity=2)

        assert book_slot(st, s_a) is None
        bk = Booking.query.filter_by(student_id=st.id, exam_id=e1.id).first()
        s_a_id, s_b_id, s_other_id, bk_id, ex2_id, e1_id = s_a.id, s_b.id, s_other.id, bk.id, ex2.id, e1.id

    login(client, "admin@emp.com", "admin123")

    # Change examiner overlap rejected
    r = client.post(f"/admin/slots/{s_a_id}/examiner", data={"examiner_id": ex2_id}, follow_redirects=True)
    assert b"overlapping slot" in r.data

    # Reschedule to other exam rejected
    r = client.post(f"/admin/bookings/{bk_id}/reschedule", data={"slot_id": s_other_id}, follow_redirects=True)
    assert b"same examination" in r.data

    # Reschedule s_a (Full, 0/1) -> s_b (Available, 1/1)
    r = client.post(f"/admin/bookings/{bk_id}/reschedule", data={"slot_id": s_b_id}, follow_redirects=True)
    assert b"Booking rescheduled" in r.data
    with app.app_context():
        sa = db.session.get(Slot, s_a_id)
        sb = db.session.get(Slot, s_b_id)
        assert sa.available_seats == 1 and sa.status == "Available"
        assert sb.available_seats == 0 and sb.status == "Full"
        assert db.session.get(Booking, bk_id).slot_id == s_b_id

    # Publish refused while Booking Open
    r = client.post(f"/admin/exams/{e1_id}/publish", data={"action": "publish"}, follow_redirects=True)
    assert b"Set the examination to Closed or Completed" in r.data

    # Close exam -> publish works, unpublish works
    client.post(f"/admin/exams/{e1_id}/status", data={"status": "Closed"})
    r = client.post(f"/admin/exams/{e1_id}/publish", data={"action": "publish"}, follow_redirects=True)
    assert b"Results published" in r.data
    with app.app_context():
        assert db.session.get(Exam, e1_id).results_published is True

    r = client.post(f"/admin/exams/{e1_id}/publish", data={"action": "unpublish"}, follow_redirects=True)
    assert b"Results hidden" in r.data
    with app.app_context():
        assert db.session.get(Exam, e1_id).results_published is False

    # Change examiner refused if slot has an evaluation
    with app.app_context():
        bk_obj = db.session.get(Booking, bk_id)
        ev = Evaluation(booking_id=bk_obj.id, examiner_id=ex2_id, total_marks=40, remarks="ok")
        db.session.add(ev)
        db.session.commit()
    r = client.post(f"/admin/slots/{s_b_id}/examiner", data={"examiner_id": ex2_id}, follow_redirects=True)
    assert b"cannot change" in r.data


# ====================================================================
# 3. EXAMINER
# ====================================================================

def test_examiner_slot_creation_validation_edit_remove_and_ownership(client):
    with app.app_context():
        c = make_course()
        ex1 = make_user("Ex1", "ex1@emp.com", "examiner")
        ex2 = make_user("Ex2", "ex2@emp.com", "examiner")
        st = make_user("Stu", "stu@emp.com", "student", extra="S10")
        today = date.today()
        # Exam 1: Draft (cannot create slots)
        e_draft = make_exam(c, name="Draft Exam", status="Draft", examiners=[ex1])
        # Exam 2: Slot Creation, expired window
        e_expired = make_exam(
            c, name="Expired Exam", status="Slot Creation", examiners=[ex1],
            sc_start=today - timedelta(days=10), sc_end=today - timedelta(days=5),
            bk_start=today - timedelta(days=4), bk_end=today + timedelta(days=2),
        )
        # Exam 3: Slot Creation, active window
        e_open = make_exam(c, name="Open Exam", duration=30, status="Slot Creation", examiners=[ex1, ex2])
        e_open_id, e_draft_id, e_exp_id = e_open.id, e_draft.id, e_expired.id
        st_id = st.id

    login(client, "ex1@emp.com", "pass123")
    today = date.today()
    tomorrow = today + timedelta(days=1)

    # Draft / expired exam rejected even via direct POST
    for bad_eid in [e_draft_id, e_exp_id]:
        r = client.post("/examiner/slots/new", data={
            "exam_id": bad_eid, "date": str(tomorrow), "start_time": "10:00", "end_time": "11:00", "capacity": "2"
        })
        assert b"cannot create slots" in r.data

    # Past date rejected
    r = client.post("/examiner/slots/new", data={
        "exam_id": e_open_id, "date": str(today - timedelta(days=1)),
        "start_time": "10:00", "end_time": "11:00", "capacity": "2"
    })
    assert b"cannot be in the past" in r.data

    # end <= start rejected
    r = client.post("/examiner/slots/new", data={
        "exam_id": e_open_id, "date": str(tomorrow),
        "start_time": "11:00", "end_time": "10:00", "capacity": "2"
    })
    assert b"after start time" in r.data

    # Shorter than duration (30 min) rejected
    r = client.post("/examiner/slots/new", data={
        "exam_id": e_open_id, "date": str(tomorrow),
        "start_time": "10:00", "end_time": "10:20", "capacity": "2"
    })
    assert b"at least 30 minutes" in r.data

    # Capacity < 1 rejected
    r = client.post("/examiner/slots/new", data={
        "exam_id": e_open_id, "date": str(tomorrow),
        "start_time": "10:00", "end_time": "11:00", "capacity": "0"
    })
    assert b"at least 1" in r.data

    # Valid slot creation
    r = client.post("/examiner/slots/new", data={
        "exam_id": e_open_id, "date": str(tomorrow),
        "start_time": "10:00", "end_time": "11:00", "capacity": "2"
    }, follow_redirects=True)
    assert b"Slot saved" in r.data

    # Overlapping slot rejected
    r = client.post("/examiner/slots/new", data={
        "exam_id": e_open_id, "date": str(tomorrow),
        "start_time": "10:30", "end_time": "11:30", "capacity": "2"
    })
    assert b"overlaps another slot" in r.data

    # Create second non-overlapping slot and test edit + remove before booking
    client.post("/examiner/slots/new", data={
        "exam_id": e_open_id, "date": str(tomorrow),
        "start_time": "12:00", "end_time": "13:00", "capacity": "2"
    })
    with app.app_context():
        slots = Slot.query.order_by(Slot.id).all()
        s1_id, s2_id = slots[0].id, slots[1].id

    # Edit s1 works
    assert client.get(f"/examiner/slots/{s1_id}/edit").status_code == 200
    r = client.post(f"/examiner/slots/{s1_id}/edit", data={
        "date": str(tomorrow), "start_time": "09:30", "end_time": "11:00", "capacity": "3"
    }, follow_redirects=True)
    assert b"Slot saved" in r.data

    # Remove s2 -> status Cancelled
    r = client.post(f"/examiner/slots/{s2_id}/remove", follow_redirects=True)
    assert b"Slot removed" in r.data
    with app.app_context():
        assert db.session.get(Slot, s2_id).status == "Cancelled"

    # Once booking starts and student books s1, edit/remove refused
    with app.app_context():
        e_open = db.session.get(Exam, e_open_id)
        e_open.status = "Booking Open"
        db.session.commit()
        s1 = db.session.get(Slot, s1_id)
        st = db.session.get(User, st_id)
        assert book_slot(st, s1) is None
        bk_id = Booking.query.filter_by(slot_id=s1_id).first().id

    r = client.post(f"/examiner/slots/{s1_id}/edit", data={
        "date": str(tomorrow), "start_time": "09:30", "end_time": "11:00", "capacity": "4"
    }, follow_redirects=True)
    assert b"can no longer be changed" in r.data
    r = client.post(f"/examiner/slots/{s1_id}/remove", follow_redirects=True)
    assert b"can no longer be removed" in r.data
    logout(client)

    # Another examiner gets 403 on s1 and bk_id
    login(client, "ex2@emp.com", "pass123")
    assert client.get(f"/examiner/slots/{s1_id}").status_code == 403
    assert client.get(f"/examiner/slots/{s1_id}/edit").status_code == 403
    assert client.post(f"/examiner/slots/{s1_id}/remove").status_code == 403
    assert client.get(f"/examiner/bookings/{bk_id}/evaluate").status_code == 403
    assert client.post(f"/examiner/bookings/{bk_id}/evaluate", data={}).status_code == 403


# ====================================================================
# 4. STUDENT / BOOKING RULES
# ====================================================================

def test_student_booking_overbooking_clash_cancel_and_history(client):
    with app.app_context():
        c = make_course()
        ex = make_user("Ex", "ex@emp.com", "examiner")
        s1 = make_user("S1", "s1@emp.com", "student", extra="R101")
        s2 = make_user("S2", "s2@emp.com", "student", extra="R102")
        s3 = make_user("S3", "s3@emp.com", "student", extra="R103")

        today = date.today()
        tomorrow = today + timedelta(days=1)

        # Draft exam (invisible to students)
        e_draft = make_exam(c, name="Secret Draft", status="Draft", examiners=[ex])
        # Slot Creation exam (not open for booking)
        e_sc = make_exam(c, name="Not Open Exam", status="Slot Creation", examiners=[ex])
        sl_sc = make_slot(e_sc, ex, day=tomorrow, start=time(9, 0), end=time(10, 0), capacity=2)
        # Booking Open, expired window
        e_exp = make_exam(
            c, name="Expired Booking", status="Booking Open", examiners=[ex],
            sc_start=today - timedelta(days=5), sc_end=today - timedelta(days=3),
            bk_start=today - timedelta(days=3), bk_end=today - timedelta(days=1),
        )
        sl_exp = make_slot(e_exp, ex, day=tomorrow, start=time(14, 0), end=time(15, 0), capacity=2)
        # Main open exam
        e_open = make_exam(c, name="Live Viva", exam_type="Viva", status="Booking Open", examiners=[ex])
        sl1 = make_slot(e_open, ex, day=tomorrow, start=time(10, 0), end=time(11, 0), capacity=2)
        sl2 = make_slot(e_open, ex, day=tomorrow, start=time(12, 0), end=time(13, 0), capacity=2)
        # Second open exam with overlapping slot on tomorrow 10:30-11:30
        e_clash = make_exam(c, name="Clash Exam", exam_type="Practical", status="Booking Open", examiners=[ex])
        sl_clash = make_slot(e_clash, ex, day=tomorrow, start=time(10, 30), end=time(11, 30), capacity=2)

        e_draft_id, sl_sc_id, sl_exp_id = e_draft.id, sl_sc.id, sl_exp.id
        e_open_id, sl1_id, sl2_id, sl_clash_id = e_open.id, sl1.id, sl2.id, sl_clash.id
        s1_id, s2_id, s3_id = s1.id, s2.id, s3.id

    # S1 checks Draft invisible and cannot book non-open/expired
    login(client, "s1@emp.com", "pass123")
    assert b"Secret Draft" not in client.get("/student/exams").data
    assert client.get(f"/student/exams/{e_draft_id}").status_code == 404

    assert b"not open" in client.post(f"/student/slots/{sl_sc_id}/book", follow_redirects=True).data
    assert b"not open" in client.post(f"/student/slots/{sl_exp_id}/book", follow_redirects=True).data

    # S1 books sl1
    r = client.post(f"/student/slots/{sl1_id}/book", follow_redirects=True)
    assert b"Slot booked successfully" in r.data

    # Duplicate booking for same exam rejected (even in sl2)
    r = client.post(f"/student/slots/{sl2_id}/book", follow_redirects=True)
    assert b"already have a booking" in r.data

    # Clash with sl_clash rejected
    r = client.post(f"/student/slots/{sl_clash_id}/book", follow_redirects=True)
    assert b"clashes with another" in r.data

    # S2 books sl1 -> capacity 2 reached -> sl1 becomes Full
    logout(client)
    login(client, "s2@emp.com", "pass123")
    r = client.post(f"/student/slots/{sl1_id}/book", follow_redirects=True)
    assert b"Slot booked successfully" in r.data
    with app.app_context():
        sl1_db = db.session.get(Slot, sl1_id)
        assert sl1_db.available_seats == 0
        assert sl1_db.status == "Full"

    # S3 tries to book sl1 -> rejected (overbooking)
    logout(client)
    login(client, "s3@emp.com", "pass123")
    r = client.post(f"/student/slots/{sl1_id}/book", follow_redirects=True)
    assert b"not available" in r.data or b"filled up" in r.data
    with app.app_context():
        sl1_db = db.session.get(Slot, sl1_id)
        assert sl1_db.available_seats == 0

    # S3 cannot cancel S1's booking (403)
    with app.app_context():
        bk_s1_id = Booking.query.filter_by(student_id=s1_id, slot_id=sl1_id, status="Booked").first().id
    assert client.post(f"/student/bookings/{bk_s1_id}/cancel").status_code == 403

    # S1 cancels -> sl1 reopens (1/2, Available), history keeps cancelled row, S1 can re-book sl2
    logout(client)
    login(client, "s1@emp.com", "pass123")
    r = client.post(f"/student/bookings/{bk_s1_id}/cancel", follow_redirects=True)
    assert b"Booking cancelled" in r.data
    with app.app_context():
        sl1_db = db.session.get(Slot, sl1_id)
        assert sl1_db.available_seats == 1
        assert sl1_db.status == "Available"
        assert db.session.get(Booking, bk_s1_id).status == "Cancelled"
        # Ensure cancel_booking cannot push available_seats > capacity
        assert cancel_booking(db.session.get(Booking, bk_s1_id)) is not None

    # S1 re-books sl2
    r = client.post(f"/student/slots/{sl2_id}/book", follow_redirects=True)
    assert b"Slot booked successfully" in r.data
    # History keeps BOTH cancelled and active booking rows
    hist = client.get("/student/bookings").data
    assert b"Cancelled" in hist and b"Booked" in hist

    # Cancel refused after booking_end
    with app.app_context():
        bk2_id = Booking.query.filter_by(student_id=s1_id, slot_id=sl2_id, status="Booked").first().id
        e_open_db = db.session.get(Exam, e_open_id)
        e_open_db.booking_end = date.today() - timedelta(days=1)
        db.session.commit()
    r = client.post(f"/student/bookings/{bk2_id}/cancel", follow_redirects=True)
    assert b"deadline has passed" in r.data


def test_student_exam_search_filter_and_profile(client):
    with app.app_context():
        c1 = make_course(code="PY101", name="Python")
        c2 = make_course(code="DB202", name="Databases")
        make_exam(c1, name="Python Viva", exam_type="Viva", status="Booking Open")
        make_exam(c2, name="SQL Practical", exam_type="Practical", status="Booking Open")
        make_user("Stu One", "s1@emp.com", "student", extra="ROLL1")
        make_user("Stu Two", "s2@emp.com", "student", extra="ROLL2")
        c1_id = c1.id

    login(client, "s1@emp.com", "pass123")
    # Text search
    r = client.get("/student/exams?q=Python").data
    assert b"Python Viva" in r and b"SQL Practical" not in r
    # Type filter
    r = client.get("/student/exams?type=Practical").data
    assert b"SQL Practical" in r and b"Python Viva" not in r
    # Course filter
    r = client.get(f"/student/exams?course_id={c1_id}").data
    assert b"Python Viva" in r and b"SQL Practical" not in r

    # Profile duplicate roll_no rejected
    r = client.post("/student/profile", data={
        "name": "Stu One", "roll_no": "ROLL2", "contact": "12345"
    })
    assert b"belongs to another student" in r.data

    # Profile update succeeds
    r = client.post("/student/profile", data={
        "name": "Stu One Renamed", "roll_no": "ROLL1-NEW", "contact": "998877"
    }, follow_redirects=True)
    assert b"Profile updated" in r.data
    assert b"Stu One Renamed" in r.data


# ====================================================================
# 5. EVALUATION & RESULTS
# ====================================================================

def test_evaluation_lifecycle_resubmit_lock_and_student_results(client):
    with app.app_context():
        c = make_course()
        ex = make_user("Ex", "ex@emp.com", "examiner")
        s1 = make_user("Stu1", "s1@emp.com", "student", extra="R1")
        s2 = make_user("Stu2", "s2@emp.com", "student", extra=None)
        e = make_exam(
            c, name="Final Demo", status="Booking Open", examiners=[ex], max_marks=50,
            rubrics=[("Design", 30), ("Viva", 20)],
        )
        # Future slot (cannot evaluate yet)
        sl_future = make_slot(e, ex, day=date.today() + timedelta(days=1), start=time(10, 0), end=time(11, 0), capacity=2)
        assert book_slot(s1, sl_future) is None
        bk1_id = Booking.query.filter_by(student_id=s1.id).first().id
        r1_id, r2_id = e.rubrics[0].id, e.rubrics[1].id
        e_id, sl_id = e.id, sl_future.id

    login(client, "ex@emp.com", "pass123")

    # Future slot date -> refused
    r = client.get(f"/examiner/bookings/{bk1_id}/evaluate", follow_redirects=True)
    assert b"only on or after the slot date" in r.data

    # Move slot to today and add a second booking
    with app.app_context():
        sl = db.session.get(Slot, sl_id)
        sl.date = date.today()
        db.session.commit()
        s2 = User.query.filter_by(email="s2@emp.com").first()
        assert book_slot(s2, sl) is None
        bk2_id = Booking.query.filter_by(student_id=s2.id).first().id

    # GET evaluate form renders 200 and slot_bookings doesn't render "None" for missing roll_no
    assert client.get(f"/examiner/bookings/{bk1_id}/evaluate").status_code == 200
    sb_resp = client.get(f"/examiner/slots/{sl_id}")
    assert sb_resp.status_code == 200
    assert b">None<" not in sb_resp.data

    # Missing criterion rejected
    r = client.post(f"/examiner/bookings/{bk1_id}/evaluate", data={
        f"score_{r1_id}": "20", "remarks": "Missing second"
    })
    assert b"between 0 and the maximum" in r.data

    # Out of range (> max or < 0) rejected
    r = client.post(f"/examiner/bookings/{bk1_id}/evaluate", data={
        f"score_{r1_id}": "35", f"score_{r2_id}": "10", "remarks": "Too high"
    })
    assert b"between 0 and the maximum" in r.data
    r = client.post(f"/examiner/bookings/{bk1_id}/evaluate", data={
        f"score_{r1_id}": "-1", f"score_{r2_id}": "10", "remarks": "Negative"
    })
    assert b"between 0 and the maximum" in r.data

    # Valid evaluation of bk1 (bk2 still Booked -> slot stays Full/Available, not Completed)
    r = client.post(f"/examiner/bookings/{bk1_id}/evaluate", data={
        f"score_{r1_id}": "25", f"score_{r2_id}": "15", "remarks": "Nice work"
    }, follow_redirects=True)
    assert b"Total: 40.0 / 50" in r.data
    with app.app_context():
        assert db.session.get(Booking, bk1_id).status == "Completed"
        assert db.session.get(Slot, sl_id).status != "Completed"

    # Re-submit edits marks, replaces RubricScore rows (no duplicates)
    r = client.post(f"/examiner/bookings/{bk1_id}/evaluate", data={
        f"score_{r1_id}": "28", f"score_{r2_id}": "18", "remarks": "Great improvement"
    }, follow_redirects=True)
    assert b"Total: 46.0 / 50" in r.data
    with app.app_context():
        ev = Evaluation.query.filter_by(booking_id=bk1_id).first()
        assert ev.total_marks == 46.0
        assert ev.remarks == "Great improvement"
        assert RubricScore.query.filter_by(evaluation_id=ev.id).count() == 2

    # Evaluate bk2 -> no Booked bookings remain -> slot becomes Completed
    r = client.post(f"/examiner/bookings/{bk2_id}/evaluate", data={
        f"score_{r1_id}": "20", f"score_{r2_id}": "10", "remarks": "Good"
    }, follow_redirects=True)
    assert b"Total: 30.0 / 50" in r.data
    with app.app_context():
        assert db.session.get(Slot, sl_id).status == "Completed"

    # Student does NOT see results before publishing
    logout(client)
    login(client, "s1@emp.com", "pass123")
    res_before = client.get("/student/results").data
    assert b"Final Demo" not in res_before
    assert b"No results have been published yet" in res_before
    logout(client)

    # Admin closes and publishes
    login(client, "admin@emp.com", "admin123")
    client.post(f"/admin/exams/{e_id}/status", data={"status": "Completed"})
    client.post(f"/admin/exams/{e_id}/publish", data={"action": "publish"})
    logout(client)

    # Examiner blocked from editing after published
    login(client, "ex@emp.com", "pass123")
    r = client.post(f"/examiner/bookings/{bk1_id}/evaluate", data={
        f"score_{r1_id}": "10", f"score_{r2_id}": "10", "remarks": "Late edit"
    }, follow_redirects=True)
    assert b"Results are published" in r.data
    logout(client)

    # Student sees published results with per-criterion marks and remarks
    login(client, "s1@emp.com", "pass123")
    res_after = client.get("/student/results").data
    assert b"Final Demo" in res_after
    assert b"46.0 / 50" in res_after
    assert b"28.0 / 30" in res_after
    assert b"18.0 / 20" in res_after
    assert b"Great improvement" in res_after
