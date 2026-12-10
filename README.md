# Examination Management Portal (EMP)
 
A role-based web application for managing examinations (Admin, Examiner, Student).
Built with Flask, Jinja2, Bootstrap, SQLite (Flask-SQLAlchemy) and Flask-Login.
 
## How to run
 
Requires Python 3.9 or newer.
 
```bash
# 1. open a terminal inside this folder (the one containing app.py)
 
# 2. create and activate a virtual environment
python -m venv venv
venv\Scripts\activate            # Windows
# source venv/bin/activate       # macOS / Linux
 
# 3. install dependencies
pip install -r requirements.txt
 
# 4. start the app (creates the SQLite database automatically on first run)
python app.py
```
 
Open **http://127.0.0.1:5000** in a browser.
 
The database file is created in code (`db.create_all()` in `app.py`) at `instance/emp.db`.
To reset everything, stop the app, delete `instance/emp.db` and start again.
 
## Login details
 
| Role  | Email          | Password |
|-------|----------------|----------|
| Admin | admin@emp.com  | admin123 |
 
The Admin account is created automatically on first run (there is no Admin registration).
Examiners and students register themselves from the login page. A new examiner can log in
only after the Admin approves the account (Admin -> Examiners -> Approve).
 
## Optional: load demo data
 
After the app has run once, run this in a second terminal (same virtual environment):
 
```bash
python seed_demo.py
```
 
It adds sample courses, examiners (including one pending approval), students, a live exam
with slots and bookings, and a finished exam with published results.
All demo accounts use the password **pass123**:
`anita@emp.com`, `vikram@emp.com` (examiners); `aarav@emp.com`, `diya@emp.com`, `kabir@emp.com` (students).
 
## Run the automated tests (optional)
 
```bash
pip install pytest
pytest
```
 
## Project structure
 
```
app.py          entry point: creates the app, registers blueprints, creates DB, seeds Admin
models.py       all database tables (SQLAlchemy models)
auth.py         register, login, logout
admin.py        Admin pages (courses, exams, rubrics, examiners, slots, bookings, search, publish)
examiner.py     Examiner pages (slots, booked students, evaluation)
student.py      Student pages (browse/search exams, book, cancel, history, results, profile)
decorators.py   role_required decorator (role-based access control)
rules.py        business rules: booking/slot windows, capacity, duplicates, cancel, reschedule
seed_demo.py    optional demo data
templates/      Jinja2 templates (base.html + admin/, examiner/, student/)
static/         Bootstrap CSS (local, works offline)
tests/          pytest test suite
```
 
## Notes
 
- Bootstrap is served locally from `static/`, so the demo works without internet.
- Phases of an exam are controlled by its status: **Slot Creation** lets examiners add slots,
  **Booking Open** lets students book. The date windows set on the exam must also include today.
- No JavaScript is used for any core feature.
 
