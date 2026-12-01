"""
decorators.py - a decorator wraps a function to add behaviour BEFORE it runs.
@role_required("admin") on a route means: "only run this route if the
logged-in user is an admin; otherwise stop."
This is how we enforce role-based access control (RBAC).
"""
from functools import wraps
from flask import abort, flash, redirect, url_for
from flask_login import login_required, current_user, logout_user


def role_required(*roles):
    def decorator(view):
        @wraps(view)            # keeps the original function's name (Flask needs unique names)
        @login_required         # check 1: must be logged in at all
        def wrapped(*args, **kwargs):
            # check 2: account must still be active (admin may deactivate mid-session)
            if current_user.status != "active":
                logout_user()
                flash("Your account is not active.", "danger")
                return redirect(url_for("auth.login"))
            # check 3: role must be allowed for this page
            if current_user.role not in roles:
                abort(403)      # 403 = Forbidden
            return view(*args, **kwargs)
        return wrapped
    return decorator
