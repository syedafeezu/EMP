"""
app.py - the entry point. Run with:  python app.py
"""
from flask import Flask, render_template, redirect, url_for
from flask_login import LoginManager, current_user
from models import db, User
from auth import auth_bp, role_home
from admin import admin_bp
from examiner import examiner_bp
from student import student_bp
from decorators import role_required

app = Flask(__name__)
app.config["SECRET_KEY"] = "5216yfhcfxsrwtypiohvhhcgdew2rwjwj"      # signs session cookies
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///emp.db"    # file lives in ./instance/

db.init_app(app)
app.register_blueprint(auth_bp)       # plug in the routes from auth.py
app.register_blueprint(admin_bp)      # all /admin/... pages
app.register_blueprint(examiner_bp)   # all /examiner/... pages
app.register_blueprint(student_bp)    # all /student/... pages

login_manager = LoginManager(app)
login_manager.login_view = "auth.login"     # redirect here if a login is required
login_manager.login_message_category = "warning"


@login_manager.user_loader
def load_user(user_id):
    """Flask-Login calls this on every request to turn the session id into a User."""
    return db.session.get(User, int(user_id))


def init_db():
    """Create all tables, and make sure the pre-existing Admin exists."""
    db.create_all()
    if not User.query.filter_by(role="admin").first():
        admin = User(name="Administrator", email="admin@emp.com", role="admin", status="active")
        admin.set_password("admin123")
        db.session.add(admin)
        db.session.commit()
        print("Admin created -> admin@emp.com / admin123")


@app.route("/")
def home():
    if current_user.is_authenticated:
        return redirect(role_home(current_user))
    return redirect(url_for("auth.login"))


if __name__ == "__main__":
    with app.app_context():
        init_db()
    app.run(debug=True)
