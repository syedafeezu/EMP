"""student.py - Student pages: dashboard, browse/search exams, book, cancel, history, results, profile."""
from datetime import date
from flask import Blueprint, render_template, request, redirect, url_for, flash, abort
from flask_login import current_user
from sqlalchemy import or_
from models import db, Course, Exam, Slot, Booking, StudentProfile
from decorators import role_required
from rules import booking_open, book_slot, cancel_booking
from admin import EXAM_TYPES

student_bp = Blueprint("student", __name__, url_prefix="/student")
student_required = role_required("student")


def my_bookings():
    return Booking.query.filter_by(student_id=current_user.id).order_by(Booking.id.desc()).all()


@student_bp.route("/")
@student_required
def dashboard():
    today = date.today()
    open_exams = [e for e in Exam.query.filter(Exam.status != "Draft").all() if booking_open(e, today)]
    free_slots = sum(1 for e in open_exams for s in e.slots if s.status == "Available")
    mine = my_bookings()
    upcoming = sorted([b for b in mine if b.status == "Booked" and b.slot.date >= today],
                      key=lambda b: (b.slot.date, b.slot.start_time))
    results = [b for b in mine if b.evaluation and b.exam.results_published]
    return render_template("student/dashboard.html", open_exams=open_exams, free_slots=free_slots,
                           upcoming=upcoming, booked_count=sum(1 for b in mine if b.status == "Booked"),
                           results=results)


@student_bp.route("/exams")
@student_required
def exams():
    q = request.args.get("q", "").strip()
    typ = request.args.get("type", "")
    course_id = request.args.get("course_id", type=int)
    query = Exam.query.join(Course).filter(Exam.status != "Draft")      # students never see drafts
    if q:
        like = f"%{q}%"
        query = query.filter(or_(Exam.name.ilike(like), Course.name.ilike(like), Course.code.ilike(like)))
    if typ:
        query = query.filter(Exam.exam_type == typ)
    if course_id:
        query = query.filter(Exam.course_id == course_id)
    found = query.order_by(Exam.id.desc()).all()
    open_ids = {e.id for e in found if booking_open(e)}
    return render_template("student/exams.html", exams=found, open_ids=open_ids, q=q, typ=typ,
                           course_id=course_id, types=EXAM_TYPES, courses=Course.query.order_by(Course.code).all())


@student_bp.route("/exams/<int:exam_id>")
@student_required
def exam_detail(exam_id):
    exam = db.get_or_404(Exam, exam_id)
    if exam.status == "Draft":
        abort(404)
    slots = sorted([s for s in exam.slots if s.status != "Cancelled"], key=lambda s: (s.date, s.start_time))
    existing = Booking.query.filter(Booking.student_id == current_user.id, Booking.exam_id == exam.id,
                                    Booking.status.in_(["Booked", "Completed"])).first()
    return render_template("student/exam_detail.html", exam=exam, slots=slots, existing=existing,
                           is_open=booking_open(exam))


@student_bp.route("/slots/<int:slot_id>/book", methods=["POST"])
@student_required
def book(slot_id):
    slot = db.get_or_404(Slot, slot_id)
    error = book_slot(current_user, slot)
    flash(error or "Slot booked successfully!", "danger" if error else "success")
    return redirect(url_for("student.exam_detail", exam_id=slot.exam_id))


@student_bp.route("/bookings")
@student_required
def bookings():
    return render_template("student/bookings.html", bookings=my_bookings(), today=date.today())


@student_bp.route("/bookings/<int:booking_id>/cancel", methods=["POST"])
@student_required
def cancel(booking_id):
    booking = db.get_or_404(Booking, booking_id)
    if booking.student_id != current_user.id:       # ownership check
        abort(403)
    error = cancel_booking(booking)
    flash(error or "Booking cancelled.", "danger" if error else "success")
    return redirect(url_for("student.bookings"))


@student_bp.route("/results")
@student_required
def results():
    done = [b for b in my_bookings() if b.evaluation and b.exam.results_published]
    return render_template("student/results.html", results=done)


@student_bp.route("/profile", methods=["GET", "POST"])
@student_required
def profile():
    p = current_user.student_profile
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        roll = request.form.get("roll_no", "").strip() or None
        clash = StudentProfile.query.filter_by(roll_no=roll).first() if roll else None
        if not name:
            flash("Name is required.", "danger")
        elif clash and clash.user_id != current_user.id:
            flash("That roll number belongs to another student.", "danger")
        else:
            if p is None:
                p = StudentProfile(user_id=current_user.id)
                db.session.add(p)
            current_user.name = name
            p.roll_no, p.contact = roll, request.form.get("contact", "").strip()
            db.session.commit()
            flash("Profile updated.", "success")
            return redirect(url_for("student.profile"))
    return render_template("student/profile.html", p=p)
