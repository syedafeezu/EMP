"""examiner.py - Examiner pages: dashboard, create/edit/remove slots, see booked students."""
from datetime import date, datetime
from flask import Blueprint, render_template, request, redirect, url_for, flash, abort
from flask_login import current_user
from models import db, Exam, Slot
from decorators import role_required
from rules import slot_creation_open, slot_editable, active_bookings, minutes_between, overlaps

examiner_bp = Blueprint("examiner", __name__, url_prefix="/examiner")
examiner_required = role_required("examiner")


def my_slot_or_404(slot_id):
    """OWNERSHIP CHECK: an examiner can only touch their own slots."""
    slot = db.get_or_404(Slot, slot_id)
    if slot.examiner_id != current_user.id:
        abort(403)
    return slot


def my_slots():
    return (Slot.query.filter_by(examiner_id=current_user.id)
            .order_by(Slot.date, Slot.start_time).all())


@examiner_bp.route("/")
@examiner_required
def dashboard():
    today = date.today()
    slots = [s for s in my_slots() if s.status != "Cancelled"]
    booked = [b for s in slots for b in active_bookings(s)]
    pending = [b for b in booked if b.evaluation is None]
    exams = current_user.assigned_exams
    open_ids = {e.id for e in exams if slot_creation_open(e, today)}
    return render_template("examiner/dashboard.html", exams=exams, open_ids=open_ids,
                           slot_count=len(slots), booked_count=len(booked), pending=pending)


@examiner_bp.route("/slots")
@examiner_required
def slots():
    slots = my_slots()
    editable_ids = {s.id for s in slots if slot_editable(s)}
    return render_template("examiner/slots.html", slots=slots, editable_ids=editable_ids)


def validate_slot(exam, d, start, end, capacity, ignore_id=None):
    if d < date.today():
        return "The slot date cannot be in the past."
    if end <= start:
        return "End time must be after start time."
    if minutes_between(start, end) < exam.duration_minutes:
        return f"The slot must be at least {exam.duration_minutes} minutes long (the exam duration)."
    if capacity < 1:
        return "Capacity must be at least 1."
    # Rule: an examiner cannot have two overlapping slots
    for s in my_slots():
        if s.id != ignore_id and s.status != "Cancelled" and s.date == d \
                and overlaps(start, end, s.start_time, s.end_time):
            return "This overlaps another slot of yours on the same day."
    return None


@examiner_bp.route("/slots/new", methods=["GET", "POST"])
@examiner_bp.route("/slots/<int:slot_id>/edit", methods=["GET", "POST"])
@examiner_required
def slot_form(slot_id=None):
    slot = my_slot_or_404(slot_id) if slot_id else None
    if slot and not slot_editable(slot):
        flash("This slot can no longer be changed (booking has started or students are booked).", "danger")
        return redirect(url_for("examiner.slots"))

    open_exams = [e for e in current_user.assigned_exams if slot_creation_open(e)]
    if not slot and not open_exams:
        flash("None of your examinations is currently accepting slots.", "warning")
        return redirect(url_for("examiner.dashboard"))

    v = {}
    if slot:
        v = dict(date=slot.date, start_time=slot.start_time.strftime("%H:%M"),
                 end_time=slot.end_time.strftime("%H:%M"), capacity=slot.capacity)
    if request.method == "POST":
        f = request.form
        v = f
        try:
            exam = slot.exam if slot else next((e for e in open_exams if e.id == int(f["exam_id"])), None)
            d = datetime.strptime(f["date"], "%Y-%m-%d").date()
            start = datetime.strptime(f["start_time"], "%H:%M").time()
            end = datetime.strptime(f["end_time"], "%H:%M").time()
            capacity = int(f["capacity"])
        except (ValueError, KeyError):
            flash("Please fill every field with valid values.", "danger")
        else:
            error = "You cannot create slots for that examination right now." if exam is None \
                else validate_slot(exam, d, start, end, capacity, ignore_id=slot.id if slot else None)
            if error:
                flash(error, "danger")
            else:
                if slot is None:
                    slot = Slot(exam_id=exam.id, examiner_id=current_user.id)
                    db.session.add(slot)
                slot.date, slot.start_time, slot.end_time = d, start, end
                slot.capacity = slot.available_seats = capacity   # safe: editable => nobody booked
                slot.status = "Available"
                db.session.commit()
                flash("Slot saved.", "success")
                return redirect(url_for("examiner.slots"))
    return render_template("examiner/slot_form.html", slot=slot, v=v, open_exams=open_exams)


@examiner_bp.route("/slots/<int:slot_id>/remove", methods=["POST"])
@examiner_required
def slot_remove(slot_id):
    slot = my_slot_or_404(slot_id)
    if not slot_editable(slot):
        flash("This slot can no longer be removed.", "danger")
    else:
        slot.status = "Cancelled"       # soft delete: keeps the record for history
        db.session.commit()
        flash("Slot removed.", "success")
    return redirect(url_for("examiner.slots"))


@examiner_bp.route("/slots/<int:slot_id>")
@examiner_required
def slot_bookings(slot_id):
    slot = my_slot_or_404(slot_id)      # only students in MY slots are visible to me
    return render_template("examiner/slot_bookings.html", slot=slot)
