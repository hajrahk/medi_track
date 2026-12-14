"""Admin-only user management, system settings, and audit log routes."""
from flask import Blueprint, flash, redirect, render_template, request, session, url_for
from werkzeug.security import generate_password_hash

from database.connection import db_cursor, fetch_all, fetch_one
from services.auth_service import role_required
from services.expiry_service import get_expiry_thresholds

bp = Blueprint("admin", __name__)


@bp.route("/users")
@role_required("Admin")
def users_page():
    users = fetch_all(
        """
        SELECT u.UserID, u.FullName, u.Username, u.Email, u.IsActive, u.CreatedAt, r.RoleName
        FROM dbo.Users u
        INNER JOIN dbo.Roles r ON r.RoleID = u.RoleID
        ORDER BY u.UserID ASC
        """
    )
    roles = fetch_all("SELECT RoleID, RoleName FROM dbo.Roles ORDER BY RoleName")
    return render_template("users.html", users=users, roles=roles)


@bp.route("/users/create", methods=["POST"])
@role_required("Admin")
def create_user():
    full_name = request.form.get("full_name", "").strip()
    username = request.form.get("username", "").strip()
    email = request.form.get("email", "").strip()
    password = request.form.get("password", "")
    role_id = request.form.get("role_id", type=int)

    if not all([full_name, username, email, password, role_id]):
        flash("All user fields are required.", "danger")
        return redirect(url_for("admin.users_page"))
    if len(password) < 8:
        flash("Password must be at least 8 characters long.", "danger")
        return redirect(url_for("admin.users_page"))

    try:
        with db_cursor() as cur:
            cur.execute("SELECT 1 FROM dbo.Users WHERE Username = ? OR Email = ?", (username, email))
            if cur.fetchone():
                raise ValueError("Username or email already exists.")
            cur.execute(
                "INSERT INTO dbo.Users (FullName, Username, Email, PasswordHash, RoleID) "
                "OUTPUT INSERTED.UserID VALUES (?, ?, ?, ?, ?)",
                (full_name, username, email, generate_password_hash(password), role_id),
            )
            new_id = cur.fetchone()[0]
            cur.execute(
                "INSERT INTO dbo.AuditLogs (UserID, Action, EntityType, EntityID, Details) VALUES (?, ?, ?, ?, ?)",
                (session["user_id"], "User Created", "User", new_id, f"Created user '{username}'"),
            )
        flash(f"User '{username}' created successfully.", "success")
    except ValueError as exc:
        flash(str(exc), "danger")
    return redirect(url_for("admin.users_page"))


@bp.route("/users/<int:user_id>/toggle", methods=["POST"])
@role_required("Admin")
def toggle_user(user_id):
    if user_id == session["user_id"]:
        flash("You cannot deactivate your own account.", "warning")
        return redirect(url_for("admin.users_page"))
    user = fetch_one("SELECT Username, IsActive FROM dbo.Users WHERE UserID = ?", (user_id,))
    if not user:
        flash("User not found.", "danger")
        return redirect(url_for("admin.users_page"))

    new_state = 0 if user["IsActive"] else 1
    with db_cursor() as cur:
        cur.execute("UPDATE dbo.Users SET IsActive = ? WHERE UserID = ?", (new_state, user_id))
        cur.execute(
            "INSERT INTO dbo.AuditLogs (UserID, Action, EntityType, EntityID, Details) VALUES (?, ?, ?, ?, ?)",
            (session["user_id"], "User Status Changed", "User", user_id,
             f"User '{user['Username']}' IsActive={new_state}"),
        )
    flash(f"User '{user['Username']}' {'activated' if new_state else 'deactivated'}.", "success")
    return redirect(url_for("admin.users_page"))


@bp.route("/settings", methods=["GET", "POST"])
@role_required("Admin")
def settings_page():
    if request.method == "POST":
        crit = request.form.get("critical_days", type=int)
        near = request.form.get("near_days", type=int)
        if not crit or not near or crit <= 0 or near <= crit:
            flash("Critical days must be > 0 and Near-Expiry days must be greater than Critical days.", "danger")
        else:
            with db_cursor() as cur:
                cur.execute(
                    "UPDATE dbo.SystemSettings SET SettingValue = ?, UpdatedAt = SYSDATETIME() "
                    "WHERE SettingKey = 'EXPIRY_CRITICAL_DAYS'",
                    (str(crit),),
                )
                cur.execute(
                    "UPDATE dbo.SystemSettings SET SettingValue = ?, UpdatedAt = SYSDATETIME() "
                    "WHERE SettingKey = 'EXPIRY_NEAR_DAYS'",
                    (str(near),),
                )
                cur.execute(
                    "INSERT INTO dbo.AuditLogs (UserID, Action, EntityType, EntityID, Details) VALUES (?, ?, ?, ?, ?)",
                    (session["user_id"], "Settings Updated", "SystemSettings", None,
                     f"EXPIRY_CRITICAL_DAYS={crit}, EXPIRY_NEAR_DAYS={near}"),
                )
            flash("Expiry alert thresholds updated.", "success")
            return redirect(url_for("admin.settings_page"))

    thresholds = get_expiry_thresholds()
    audit_logs = fetch_all(
        """
        SELECT TOP 40 a.AuditID, a.Action, a.EntityType, a.EntityID, a.ActionDate, a.Details,
               ISNULL(u.Username, 'System') AS Username
        FROM dbo.AuditLogs a
        LEFT JOIN dbo.Users u ON u.UserID = a.UserID
        ORDER BY a.ActionDate DESC, a.AuditID DESC
        """
    )
    return render_template("settings.html", thresholds=thresholds, audit_logs=audit_logs)
