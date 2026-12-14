"""Authentication, session handling, role checks and CSRF protection."""
import secrets
from functools import wraps

from flask import abort, flash, g, redirect, request, session, url_for
from werkzeug.security import check_password_hash

from database.connection import fetch_one


def authenticate(username, password):
    """Return the user dict if credentials are valid and the account is active, else None."""
    user = fetch_one(
        "SELECT u.UserID, u.FullName, u.Username, u.PasswordHash, u.IsActive, r.RoleName "
        "FROM dbo.Users u JOIN dbo.Roles r ON r.RoleID = u.RoleID WHERE u.Username = ?",
        (username,),
    )
    if user and user["IsActive"] and check_password_hash(user["PasswordHash"], password):
        return user
    return None


def login_user(user):
    session.clear()
    session["user_id"] = user["UserID"]
    session["username"] = user["Username"]
    session["full_name"] = user["FullName"]
    session["role"] = user["RoleName"]
    session["csrf_token"] = secrets.token_hex(16)


def logout_user():
    session.clear()


def login_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        if "user_id" not in session:
            flash("Please sign in to continue.", "warning")
            return redirect(url_for("auth.login", next=request.path))
        return view(*args, **kwargs)
    return wrapper


def role_required(*roles):
    """Backend permission check: 403 unless the session role is one of `roles`."""
    def decorator(view):
        @wraps(view)
        @login_required
        def wrapper(*args, **kwargs):
            if session.get("role") not in roles:
                abort(403)
            return view(*args, **kwargs)
        return wrapper
    return decorator


def csrf_token():
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_hex(16)
    return session["csrf_token"]


def verify_csrf():
    """Reject state-changing requests that lack a valid CSRF token."""
    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        token = request.form.get("csrf_token") or request.headers.get("X-CSRF-Token")
        if not token or token != session.get("csrf_token"):
            abort(400, "Invalid or missing CSRF token")
