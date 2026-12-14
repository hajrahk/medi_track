from urllib.parse import urlparse

from flask import Blueprint, flash, redirect, render_template, request, session, url_for

from services.auth_service import authenticate, login_user, logout_user

bp = Blueprint("auth", __name__)


def _safe_next(target):
    """Only allow same-site relative redirects."""
    if target and target.startswith("/") and not urlparse(target).netloc:
        return target
    return url_for("dashboard.index")


@bp.route("/login", methods=["GET", "POST"])
def login():
    if "user_id" in session:
        return redirect(url_for("dashboard.index"))
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        try:
            user = authenticate(username, password)
        except Exception:
            flash("Database unavailable. Check the connection and try again.", "danger")
            return render_template("login.html"), 503
        if user:
            login_user(user)
            return redirect(_safe_next(request.args.get("next")))
        flash("Invalid username or password.", "danger")
    return render_template("login.html")


@bp.route("/logout", methods=["POST"])
def logout():
    logout_user()
    flash("You have been signed out.", "success")
    return redirect(url_for("auth.login"))
