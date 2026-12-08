"""
rules.py - ALL the business rules in one place (windows, capacity, duplicates).
Routes call these functions; routes themselves stay thin.
Each book/cancel function returns an error message string, or None on success.
"""
from datetime import date, datetime
from models import db, Slot, Booking


def slot_creation_open(exam, today=None):
    """Examiners may add slots only while status is 'Slot Creation' AND today is inside the window."""
    today = today or date.today()
    return (exam.status == "Slot Creation"
            and exam.slot_creation_start <= today <= exam.slot_creation_end)


def booking_open(exam, today=None):
    """Students may book only while status is 'Booking Open' AND today is inside the window."""
    today = today or date.today()
    return (exam.status == "Booking Open"
            and exam.booking_start <= today <= exam.booking_end)


def active_bookings(slot):
    return [b for b in slot.bookings if b.status == "Booked"]


def slot_editable(slot):
    """Examiner may change/remove a slot only before booking starts: nobody booked, phase not past slot creation."""
    return (slot.status != "Cancelled" and slot.exam.status in ("Draft", "Slot Creation")
            and not [b for b in slot.bookings if b.status in ("Booked", "Completed")])


def minutes_between(start, end):
    return int((datetime.combine(date.min, end) - datetime.combine(date.min, start)).total_seconds() // 60)


def overlaps(s1, e1, s2, e2):
    """Two time ranges overlap if each starts before the other ends."""
    return s1 < e2 and s2 < e1


def book_slot(student, slot, today=None):
    today = today or date.today()
    exam = slot.exam
    if not booking_open(exam, today):
        return "Booking is not open for this examination."
    if slot.status != "Available":
        return "This slot is not available."
    if slot.date < today:
        return "This slot is in the past."
    # Rule: one booking per examination (cancelled ones don't count, so re-booking is allowed)
    if Booking.query.filter(Booking.student_id == student.id, Booking.exam_id == exam.id,
                            Booking.status.in_(["Booked", "Completed"])).first():
        return "You already have a booking for this examination."
    # Rule: a student cannot be in two places at once
    for b in Booking.query.filter_by(student_id=student.id, status="Booked"):
        o = b.slot
        if o.date == slot.date and overlaps(slot.start_time, slot.end_time, o.start_time, o.end_time):
            return "This slot clashes with another of your bookings."
    # Rule: never exceed capacity. The seat is taken with ONE atomic UPDATE:
    #   UPDATE slot SET available_seats = available_seats - 1 WHERE id=? AND available_seats > 0
    # If two students click at the same instant, only one UPDATE finds a seat left.
    taken = (Slot.query.filter(Slot.id == slot.id, Slot.status == "Available", Slot.available_seats > 0)
             .update({Slot.available_seats: Slot.available_seats - 1}))
    if taken == 0:
        db.session.rollback()
        return "Sorry, this slot just filled up."
    db.session.add(Booking(student_id=student.id, slot_id=slot.id, exam_id=exam.id))
    db.session.flush()
    db.session.refresh(slot)
    if slot.available_seats == 0:
        slot.status = "Full"            # Rule: auto-close when capacity is reached
    db.session.commit()
    return None


def cancel_booking(booking, today=None):
    today = today or date.today()
    if booking.status != "Booked":
        return "Only active bookings can be cancelled."
    if today > booking.exam.booking_end:
        return "The booking deadline has passed, so this booking can no longer be cancelled."
    slot = booking.slot
    booking.status = "Cancelled"        # the row is kept: booking history is never deleted
    Slot.query.filter(Slot.id == slot.id).update({Slot.available_seats: Slot.available_seats + 1})
    db.session.refresh(slot)
    if slot.status == "Full":
        slot.status = "Available"       # a seat is free again, re-open the slot
    db.session.commit()
    return None


def reschedule_booking(booking, new_slot, today=None):
    """Admin moves a student to another slot of the SAME exam. Booking window is ignored (admin exception),
    but seats, clashes and status are still checked."""
    today = today or date.today()
    old = booking.slot
    if booking.status != "Booked":
        return "Only active (not yet evaluated) bookings can be rescheduled."
    if new_slot.exam_id != booking.exam_id:
        return "The new slot must belong to the same examination."
    if new_slot.id == old.id:
        return "The student is already booked in that slot."
    if new_slot.status != "Available":
        return "The new slot is not available."
    if new_slot.date < today:
        return "The new slot is in the past."
    for b in Booking.query.filter_by(student_id=booking.student_id, status="Booked"):
        if b.id != booking.id and b.slot.date == new_slot.date and \
                overlaps(new_slot.start_time, new_slot.end_time, b.slot.start_time, b.slot.end_time):
            return "That slot clashes with another booking of this student."
    # same atomic seat-taking trick as book_slot()
    taken = (Slot.query.filter(Slot.id == new_slot.id, Slot.status == "Available", Slot.available_seats > 0)
             .update({Slot.available_seats: Slot.available_seats - 1}))
    if taken == 0:
        db.session.rollback()
        return "The new slot has no free seats."
    Slot.query.filter(Slot.id == old.id).update({Slot.available_seats: Slot.available_seats + 1})  # free the old seat
    booking.slot_id = new_slot.id
    db.session.flush()
    db.session.refresh(new_slot)
    db.session.refresh(old)
    if new_slot.available_seats == 0:
        new_slot.status = "Full"
    if old.status == "Full":
        old.status = "Available"
    db.session.commit()
    return None
