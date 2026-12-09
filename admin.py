"""
admin.py - every Admin page. All routes live under /admin and are protected
by @admin_required (our role_required("admin") decorator from Step 2).
"""
from datetime import datetime
from flask import Blueprint, render_template, request, redirect, url_for, flash, abort
from sqlalchemy import or_
from models import (db, User, ExaminerProfile, StudentProfile, Course, Exam,
                    Rubric, RubricScore, Slot, Booking)
from decorators import role_required
from rules import overlaps, reschedule_booking

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")
admin_required = role_required("admin")

EXAM_TYPES = ["Viva", "Practical", "Project Demo", "Assessment"]
EXAM_STATUSES = ["Draft", "Slot Creation", "Booking Open", "Closed", "Completed"]


def parse_date(text):
    """'2026-12-20' (from <input type=date>) -> a Python date."""
    return datetime.strptime(text, "%Y-%m-%d").date()


# ------------------------------------------------------------------ dashboard
@admin_bp.route("/")
@admin_required
def dashboard():
    stats = {
        "Courses": Course.query.count(),
        "Examinations": Exam.query.count(),
        "Examiners": User.query.filter_by(role="examiner").count(),
        "Students": User.query.filter_by(role="student").count(),
        "Exam slots": Slot.query.count(),
        "Bookings": Booking.query.count(),
    }
    pending = User.query.filter_by(role="examiner", status="pending").count()
    return render_template("admin/dashboard.html", stats=stats, pending=pending)


# -------------------------------------------------------------------- courses
@admin_bp.route("/courses")
@admin_required
def courses():
    return render_template("admin/courses.html", courses=Course.query.order_by(Course.code).all())


@admin_bp.route("/courses/new", methods=["GET", "POST"])
@admin_bp.route("/courses/<int:course_id>/edit", methods=["GET", "POST"])
@admin_required
def course_form(course_id=None):
    course = db.get_or_404(Course, course_id) if course_id else None
    if request.method == "POST":
        code = request.form.get("code", "").strip().upper()
        name = request.form.get("name", "").strip()
        clash = Course.query.filter_by(code=code).first()
        if not code or not name:
            flash("Course code and name are required.", "danger")
        elif clash and (course is None or clash.id != course.id):
            flash("Another course already uses that code.", "danger")
        else:
            if course is None:
                course = Course()
                db.session.add(course)
            course.code, course.name = code, name
            course.description = request.form.get("description", "").strip()
            course.status = request.form.get("status", "active")
            db.session.commit()
            flash("Course saved.", "success")
            return redirect(url_for("admin.courses"))
    return render_template("admin/course_form.html", course=course)


@admin_bp.route("/courses/<int:course_id>/delete", methods=["POST"])
@admin_required
def course_delete(course_id):
    course = db.get_or_404(Course, course_id)
    if course.exams:
        flash("This course has examinations. Set it to inactive instead of deleting.", "danger")
    else:
        db.session.delete(course)
        db.session.commit()
        flash("Course deleted.", "success")
    return redirect(url_for("admin.courses"))


# ---------------------------------------------------------------------- exams
@admin_bp.route("/exams")
@admin_required
def exams():
    return render_template("admin/exams.html", exams=Exam.query.order_by(Exam.id.desc()).all())


def exam_values(exam):
    """Current values of an exam as a dict, used to pre-fill the edit form."""
    if exam is None:
        return {}
    keys = ["course_id", "name", "exam_type", "duration_minutes", "max_marks",
            "slot_creation_start", "slot_creation_end", "booking_start", "booking_end"]
    return {k: getattr(exam, k) for k in keys}


def validate_exam(d, exam):
    """Returns an error message, or None if the data is fine."""
    if not d["name"]:
        return "Examination name is required."
    if d["exam_type"] not in EXAM_TYPES:
        return "Invalid examination type."
    if db.session.get(Course, d["course_id"]) is None:
        return "Choose a valid course."
    if d["duration_minutes"] <= 0 or d["max_marks"] <= 0:
        return "Duration and maximum marks must be positive."
    if d["slot_creation_start"] > d["slot_creation_end"]:
        return "Slot creation end date must not be before its start date."
    if d["booking_start"] > d["booking_end"]:
        return "Booking end date must not be before its start date."
    if d["booking_start"] < d["slot_creation_start"]:
        return "Booking cannot start before slot creation starts."
    if exam and sum(r.max_marks for r in exam.rubrics) > d["max_marks"]:
        return "Maximum marks cannot be lower than the total of the existing rubrics."
    if exam and exam.status != "Draft" and d["max_marks"] != exam.max_marks:
        return "Maximum marks can only be changed while the exam is in Draft."
    return None


@admin_bp.route("/exams/new", methods=["GET", "POST"])
@admin_bp.route("/exams/<int:exam_id>/edit", methods=["GET", "POST"])
@admin_required
def exam_form(exam_id=None):
    exam = db.get_or_404(Exam, exam_id) if exam_id else None
    values = exam_values(exam)
    if request.method == "POST":
        f = request.form
        values = f                                 # keep what the user typed if there is an error
        try:
            data = dict(
                course_id=int(f["course_id"]), name=f["name"].strip(), exam_type=f["exam_type"],
                duration_minutes=int(f["duration_minutes"]), max_marks=int(f["max_marks"]),
                slot_creation_start=parse_date(f["slot_creation_start"]),
                slot_creation_end=parse_date(f["slot_creation_end"]),
                booking_start=parse_date(f["booking_start"]),
                booking_end=parse_date(f["booking_end"]))
        except (ValueError, KeyError):
            flash("Please fill every field with valid values.", "danger")
        else:
            error = validate_exam(data, exam)
            if error:
                flash(error, "danger")
            else:
                if exam is None:
                    exam = Exam()
                    db.session.add(exam)
                for key, val in data.items():
                    setattr(exam, key, val)
                db.session.commit()
                flash("Examination saved.", "success")
                return redirect(url_for("admin.exam_detail", exam_id=exam.id))
    courses = Course.query.filter_by(status="active").order_by(Course.code).all()
    return render_template("admin/exam_form.html", exam=exam, v=values, courses=courses, types=EXAM_TYPES)


@admin_bp.route("/exams/<int:exam_id>")
@admin_required
def exam_detail(exam_id):
    exam = db.get_or_404(Exam, exam_id)
    examiners = User.query.filter_by(role="examiner", status="active").order_by(User.name).all()
    total = sum(r.max_marks for r in exam.rubrics)
    pending_eval = Booking.query.filter_by(exam_id=exam.id, status="Booked").count()
    return render_template("admin/exam_detail.html", exam=exam, examiners=examiners,
                           total=total, statuses=EXAM_STATUSES, pending_eval=pending_eval)


@admin_bp.route("/exams/<int:exam_id>/delete", methods=["POST"])
@admin_required
def exam_delete(exam_id):
    exam = db.get_or_404(Exam, exam_id)
    if exam.slots:
        flash("This examination already has slots. Set its status to Closed instead.", "danger")
        return redirect(url_for("admin.exam_detail", exam_id=exam.id))
    db.session.delete(exam)
    db.session.commit()
    flash("Examination deleted.", "success")
    return redirect(url_for("admin.exams"))


@admin_bp.route("/exams/<int:exam_id>/status", methods=["POST"])
@admin_required
def exam_status(exam_id):
    """This one form is how Admin opens/closes slot creation and booking."""
    exam = db.get_or_404(Exam, exam_id)
    new = request.form.get("status")
    if new not in EXAM_STATUSES:
        abort(400)
    if exam.status == "Draft" and new != "Draft":
        if not exam.rubrics or sum(r.max_marks for r in exam.rubrics) != exam.max_marks:
            flash("Rubric marks must add up to the exam's maximum marks before leaving Draft.", "danger")
            return redirect(url_for("admin.exam_detail", exam_id=exam.id))
        if not exam.examiners:
            flash("Assign at least one examiner before leaving Draft.", "danger")
            return redirect(url_for("admin.exam_detail", exam_id=exam.id))
    exam.status = new
    db.session.commit()
    flash(f"Status changed to {new}.", "success")
    return redirect(url_for("admin.exam_detail", exam_id=exam.id))


@admin_bp.route("/exams/<int:exam_id>/examiners", methods=["POST"])
@admin_required
def exam_assign_examiners(exam_id):
    exam = db.get_or_404(Exam, exam_id)
    ids = set(request.form.getlist("examiner_ids", type=int))
    in_use = {s.examiner_id for s in exam.slots if s.status != "Cancelled"}
    if in_use - ids:
        flash("An examiner who already has slots for this exam cannot be removed. "
              "Use 'change examiner' on the slot instead.", "danger")
    else:
        exam.examiners = User.query.filter(User.id.in_(ids), User.role == "examiner").all()
        db.session.commit()
        flash("Assigned examiners updated.", "success")
    return redirect(url_for("admin.exam_detail", exam_id=exam.id))


# -------------------------------------------------------------------- rubrics
@admin_bp.route("/exams/<int:exam_id>/rubrics", methods=["POST"])
@admin_required
def rubric_add(exam_id):
    exam = db.get_or_404(Exam, exam_id)
    f = request.form
    back = redirect(url_for("admin.exam_detail", exam_id=exam.id))
    if exam.status != "Draft":
        flash("Rubrics can only be changed while the exam is in Draft.", "danger")
        return back
    try:
        marks = int(f["max_marks"])
        weight = float(f.get("weightage") or 0)
    except (ValueError, KeyError):
        flash("Marks and weightage must be numbers.", "danger")
        return back
    criterion = f.get("criterion", "").strip()
    total = sum(r.max_marks for r in exam.rubrics)
    if not criterion or marks <= 0 or not 0 <= weight <= 100:
        flash("Enter a criterion name, positive marks, and weightage between 0 and 100.", "danger")
    elif total + marks > exam.max_marks:
        flash(f"Rubric total would be {total + marks}, above the exam maximum of {exam.max_marks}.", "danger")
    else:
        db.session.add(Rubric(exam_id=exam.id, criterion=criterion, max_marks=marks,
                              weightage=weight, description=f.get("description", "").strip()))
        db.session.commit()
        flash("Rubric criterion added.", "success")
    return back


@admin_bp.route("/rubrics/<int:rubric_id>/delete", methods=["POST"])
@admin_required
def rubric_delete(rubric_id):
    rubric = db.get_or_404(Rubric, rubric_id)
    exam_id = rubric.exam_id
    if rubric.exam.status != "Draft":
        flash("Rubrics can only be changed while the exam is in Draft.", "danger")
    elif RubricScore.query.filter_by(rubric_id=rubric.id).first():
        flash("Marks were already given using this criterion.", "danger")
    else:
        db.session.delete(rubric)
        db.session.commit()
        flash("Rubric criterion removed.", "success")
    return redirect(url_for("admin.exam_detail", exam_id=exam_id))


# ------------------------------------------------------------------ examiners
@admin_bp.route("/examiners")
@admin_required
def examiners():
    q = request.args.get("q", "").strip()
    query = User.query.filter_by(role="examiner")
    if q:
        query = query.filter(or_(User.name.ilike(f"%{q}%"), User.email.ilike(f"%{q}%")))
    people = sorted(query.order_by(User.name).all(), key=lambda u: u.status != "pending")  # pending first
    return render_template("admin/examiners.html", people=people, q=q)


@admin_bp.route("/examiners/new", methods=["GET", "POST"])
@admin_required
def examiner_new():
    if request.method == "POST":
        f = request.form
        name, email = f.get("name", "").strip(), f.get("email", "").strip().lower()
        if not name or not email or len(f.get("password", "")) < 6:
            flash("Name, email and a password of 6+ characters are required.", "danger")
        elif User.query.filter_by(email=email).first():
            flash("That email is already registered.", "danger")
        else:
            user = User(name=name, email=email, role="examiner", status="active")  # Admin-added = pre-approved
            user.set_password(f["password"])
            db.session.add(user)
            db.session.flush()
            db.session.add(ExaminerProfile(user_id=user.id, department=f.get("department", "").strip(),
                                           contact=f.get("contact", "").strip()))
            db.session.commit()
            flash("Examiner added and approved.", "success")
            return redirect(url_for("admin.examiners"))
    return render_template("admin/examiner_form.html")


@admin_bp.route("/examiners/<int:user_id>/<action>", methods=["POST"])
@admin_required
def examiner_action(user_id, action):
    user = db.get_or_404(User, user_id)
    new_status = {"approve": "active", "activate": "active", "deactivate": "deactivated"}.get(action)
    if user.role != "examiner" or new_status is None:
        abort(400)
    user.status = new_status
    db.session.commit()
    flash(f"{user.name} is now {new_status}.", "success")
    return redirect(url_for("admin.examiners"))


# --------------------------------------------------------------------- search
@admin_bp.route("/search")
@admin_required
def search():
    """Students, examiners, exams or bookings, by name or ID."""
    q = request.args.get("q", "").strip()
    kind = request.args.get("type", "students")
    like = f"%{q}%"
    qid = int(q) if q.isdigit() else -1          # numbers also match as IDs

    if kind == "students":
        query = User.query.filter_by(role="student").outerjoin(StudentProfile)
        if q:
            query = query.filter(or_(User.name.ilike(like), User.email.ilike(like),
                                     StudentProfile.roll_no.ilike(like), User.id == qid))
        results = query.order_by(User.name).all()
    elif kind == "examiners":
        query = User.query.filter_by(role="examiner")
        if q:
            query = query.filter(or_(User.name.ilike(like), User.email.ilike(like), User.id == qid))
        results = query.order_by(User.name).all()
    elif kind == "exams":
        query = Exam.query.join(Course)
        if q:
            query = query.filter(or_(Exam.name.ilike(like), Course.name.ilike(like),
                                     Course.code.ilike(like), Exam.id == qid))
        results = query.order_by(Exam.id.desc()).all()
    elif kind == "bookings":
        query = (Booking.query.join(User, Booking.student_id == User.id)
                 .join(Exam, Booking.exam_id == Exam.id))
        if q:
            query = query.filter(or_(User.name.ilike(like), Exam.name.ilike(like), Booking.id == qid))
        results = query.order_by(Booking.id.desc()).all()
    else:
        abort(404)
    return render_template("admin/search.html", results=results, q=q, kind=kind)


# ------------------------------------------------------- publish results
@admin_bp.route("/exams/<int:exam_id>/publish", methods=["POST"])
@admin_required
def exam_publish(exam_id):
    exam = db.get_or_404(Exam, exam_id)
    action = request.form.get("action")
    if action == "publish":
        if exam.status not in ("Closed", "Completed"):
            flash("Set the examination to Closed or Completed before publishing results.", "danger")
        else:
            exam.results_published = True
            db.session.commit()
            pending = Booking.query.filter_by(exam_id=exam.id, status="Booked").count()
            if pending:
                flash(f"Results published. {pending} booking(s) are still unevaluated and show no result.", "warning")
            else:
                flash("Results published.", "success")
    elif action == "unpublish":
        exam.results_published = False
        db.session.commit()
        flash("Results hidden from students again.", "success")
    else:
        abort(400)
    return redirect(url_for("admin.exam_detail", exam_id=exam.id))


# ---------------------------------------------------- all slots / bookings
@admin_bp.route("/slots")
@admin_required
def slots():
    exam_id = request.args.get("exam_id", type=int)
    query = Slot.query
    if exam_id:
        query = query.filter_by(exam_id=exam_id)
    return render_template("admin/slots.html", slots=query.order_by(Slot.date.desc(), Slot.start_time).all(),
                           exams=Exam.query.order_by(Exam.name).all(), exam_id=exam_id)


@admin_bp.route("/bookings")
@admin_required
def bookings():
    exam_id = request.args.get("exam_id", type=int)
    status = request.args.get("status", "")
    query = Booking.query
    if exam_id:
        query = query.filter_by(exam_id=exam_id)
    if status:
        query = query.filter_by(status=status)
    return render_template("admin/bookings.html", bookings=query.order_by(Booking.id.desc()).all(),
                           exams=Exam.query.order_by(Exam.name).all(), exam_id=exam_id, status=status)


@admin_bp.route("/bookings/<int:booking_id>/reschedule", methods=["GET", "POST"])
@admin_required
def reschedule(booking_id):
    booking = db.get_or_404(Booking, booking_id)
    if booking.status != "Booked":
        flash("Only active bookings can be rescheduled.", "danger")
        return redirect(url_for("admin.bookings"))
    if request.method == "POST":
        slot_id = request.form.get("slot_id", type=int)
        new_slot = db.session.get(Slot, slot_id) if slot_id else None
        error = "Choose a slot." if new_slot is None else reschedule_booking(booking, new_slot)
        if error:
            flash(error, "danger")
        else:
            flash("Booking rescheduled.", "success")
            return redirect(url_for("admin.bookings"))
    options = [s for s in booking.exam.slots if s.id != booking.slot_id and s.status == "Available"]
    return render_template("admin/reschedule.html", booking=booking, options=options)


@admin_bp.route("/slots/<int:slot_id>/examiner", methods=["GET", "POST"])
@admin_required
def slot_change_examiner(slot_id):
    slot = db.get_or_404(Slot, slot_id)
    if slot.status in ("Cancelled", "Completed") or any(b.evaluation for b in slot.bookings):
        flash("This slot is cancelled, completed or already evaluated, so its examiner cannot change.", "danger")
        return redirect(url_for("admin.slots"))
    candidates = (User.query.filter(User.role == "examiner", User.status == "active",
                                    User.id != slot.examiner_id).order_by(User.name).all())
    if request.method == "POST":
        new = db.session.get(User, request.form.get("examiner_id", type=int) or 0)
        if new not in candidates:
            flash("Choose a valid active examiner.", "danger")
        elif any(overlaps(slot.start_time, slot.end_time, s.start_time, s.end_time)
                 for s in Slot.query.filter(Slot.examiner_id == new.id, Slot.date == slot.date,
                                            Slot.status != "Cancelled", Slot.id != slot.id)):
            flash(f"{new.name} already has an overlapping slot at that time.", "danger")
        else:
            slot.examiner_id = new.id
            if new not in slot.exam.examiners:
                slot.exam.examiners.append(new)       # keep the exam's examiner list consistent
            db.session.commit()
            flash(f"Examiner changed to {new.name}.", "success")
            return redirect(url_for("admin.slots"))
    return render_template("admin/change_examiner.html", slot=slot, candidates=candidates)
