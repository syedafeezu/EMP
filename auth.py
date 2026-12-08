"""
auth.py - register, login, logout.
A Blueprint is a group of routes kept in its own file. app.py plugs it in.
"""
from flask import Blueprint, render_template, request, redirect, url_for, flash, abort
from flask_login import login_user, logout_user, login_required, current_user
from models import db, User, StudentProfile, ExaminerProfile

auth_bp = Blueprint("auth", __name__)


def role_home(user):
    """Where each role lands after login."""
    return url_for({"admin": "admin.dashboard",
                    "examiner": "examiner.dashboard",
                    "student": "student.dashboard"}[user.role])


@auth_bp.route("/register/<role>", methods=["GET", "POST"])
def register(role):
    # SECURITY: role comes from the URL, so never trust it. Admin can't be registered.
    if role not in ("student", "examiner"):
        abort(404)

    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        confirm = request.form.get("confirm", "")
        contact = request.form.get("contact", "").strip()
        extra = request.form.get("extra", "").strip()   # roll no (student) / department (examiner)

        # ---- backend validation: runs on the server, can't be bypassed ----
        if not name or not email or not password:
            flash("Name, email and password are required.", "danger")
        elif len(password) < 6:
            flash("Password must be at least 6 characters.", "danger")
        elif password != confirm:
            flash("Passwords do not match.", "danger")
        elif User.query.filter_by(email=email).first():
            flash("That email is already registered.", "danger")
        elif role == "student" and extra and StudentProfile.query.filter_by(roll_no=extra).first():
            flash("That roll number is already registered.", "danger")
        else:
            # examiners start 'pending' until Admin approves; students are active at once
            user = User(name=name, email=email, role=role,
                        status="pending" if role == "examiner" else "active")
            user.set_password(password)
            db.session.add(user)
            db.session.flush()      # sends INSERT now so user.id exists, without committing yet

            if role == "student":
                db.session.add(StudentProfile(user_id=user.id, roll_no=extra or None, contact=contact))
            else:
                db.session.add(ExaminerProfile(user_id=user.id, department=extra, contact=contact))
            db.session.commit()     # both rows saved together or not at all

            if role == "examiner":
                flash("Registered! You can log in after the Admin approves your account.", "info")
            else:
                flash("Registered! Please log in.", "success")
            return redirect(url_for("auth.login"))

    return render_template("register.html", role=role)


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(role_home(current_user))

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        user = User.query.filter_by(email=email).first()

        # same message for "no such user" and "wrong password" so attackers learn nothing
        if user is None or not user.check_password(password):
            flash("Invalid email or password.", "danger")
        elif user.status == "pending":
            flash("Your examiner account is awaiting Admin approval.", "warning")
        elif user.status == "deactivated":
            flash("Your account has been deactivated. Contact the Admin.", "danger")
        else:
            login_user(user)        # stores user.id in the signed session cookie
            return redirect(role_home(user))

    return render_template("login.html")


@auth_bp.route("/logout")
@login_required
def logout():
    logout_user()
    flash("Logged out.", "info")
    return redirect(url_for("auth.login"))
