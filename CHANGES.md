# Changes Made to EMP

This document lists every file modified or added during QA testing, what was wrong in plain English, what was changed, and why—so you can explain every line in a viva.

---

## Modified Files

### 1. `templates/base.html`
- **What was wrong:** The app loaded Bootstrap 5.3.3 from a CDN (`cdn.jsdelivr.net`), so pages would lose all styling when run offline (for example during a local viva demo).
- **What changed:** Downloaded Bootstrap 5.3.3 CSS to `static/bootstrap.min.css` and changed the `<link>` tag to `{{ url_for('static', filename='bootstrap.min.css') }}`.
- **Why:** Ensures the portal looks identical and works completely offline without external network access.

### 2. `templates/admin/search.html`
- **What was wrong:** When a student registered without a roll number (`roll_no` stored as `None`), `{{ u.student_profile.roll_no if u.student_profile }}` checked that `student_profile` existed and then printed the Python `None` value as the literal word `"None"` in the HTML table (and the same could happen for `contact` or an examiner's `department` if `None`).
- **What changed:** Added `or ''` (e.g., `{{ u.student_profile.roll_no or '' if u.student_profile }}`).
- **Why:** Blank optional fields now render as empty table cells instead of the word `"None"`.

### 3. `templates/examiner/slot_bookings.html`
- **What was wrong:** Same `None` display bug—if a booked student had `roll_no = None`, the examiner's slot student list printed `"None"` in the Roll no column.
- **What changed:** Added `or ''` to `b.student.student_profile.roll_no or ''`.
- **Why:** Optional roll numbers render cleanly as blank when not set.

### 4. `templates/admin/exam_detail.html`
- **What was wrong:** An examiner's `department` or a rubric's `description` could print `"None"` if stored as `None` in the database.
- **What changed:** Added `or ''` to both expressions (`u.examiner_profile.department or ''` and `r.description or ''`).
- **Why:** Prevents `"None"` from appearing in the UI when optional fields are null.

### 5. `templates/admin/examiners.html`
- **What was wrong:**
  1. `department` and `contact` could render `"None"` if stored as `None`.
  2. Status badge and action button dictionaries used direct indexing (`[u.status]`), which raises a Jinja `KeyError` (500 Internal Server Error) if an unexpected status value ever appears.
- **What changed:** Added `or ''` to `department` and `contact`, and switched `[u.status]` to `.get(u.status, ...)` with safe defaults.
- **Why:** Prevents `"None"` text in table cells and prevents template crashes on unexpected status strings.

### 6. `templates/admin/slots.html`, `templates/examiner/slots.html`, `templates/admin/bookings.html`, `templates/student/bookings.html`
- **What was wrong:** Status badge color lookups used direct dictionary indexing (`{...}[s.status]` / `{...}[b.status]`), which crashes with a `KeyError` (500 error) if an unexpected status string is ever present.
- **What changed:** Replaced `[...]` with `.get(..., 'secondary')`.
- **Why:** Safe fallback styling so templates never crash with a 500 error.

### 7. `rules.py`
- **What was wrong:**
  1. `slot_creation_open()`, `booking_open()`, and `cancel_booking()` compared `today` against exam date columns without checking for `None` first, which would raise a `TypeError` if any date was `None`.
  2. `cancel_booking()` and `reschedule_booking()` incremented `Slot.available_seats` by 1 without checking `Slot.available_seats < Slot.capacity`. If an inconsistent row or edge case ever occurred, `available_seats` could exceed `capacity`.
- **What changed:**
  1. Added `is not None` / truthiness checks on `slot_creation_start`, `slot_creation_end`, `booking_start`, and `booking_end`.
  2. Added `Slot.available_seats < Slot.capacity` to the `UPDATE` filter in `cancel_booking()` and `reschedule_booking()`.
- **Why:** Prevents `TypeError` on missing dates and guarantees the invariant `0 <= available_seats <= capacity` at the database level.

### 8. `admin.py`
- **What was wrong:** In `exam_form()`, the Course dropdown only loaded courses with `status == "active"`. If an existing exam belonged to a course that was later marked `"inactive"`, opening the Edit Exam form omitted the exam's current course from the `<select>` dropdown—silently changing the exam's course on save.
- **What changed:** When editing an existing exam, the query uses `or_(Course.status == "active", Course.id == exam.course_id)`.
- **Why:** Existing exams keep their assigned course visible in the dropdown even if that course was later deactivated.

---

## Added Files

- `static/bootstrap.min.css`: Official Bootstrap 5.3.3 minified CSS for offline use.
- `tests/test_emp.py`: Automated `pytest` suite (13 tests) using a temporary SQLite database per test and relative dates around `date.today()`, covering auth/RBAC, admin CRUD/rubrics/rescheduling/search/publishing, examiner slot rules/ownership, student booking/overbooking/clash/cancel/history/profile, and evaluation/results.
- `CHANGES.md`: This viva preparation summary.
