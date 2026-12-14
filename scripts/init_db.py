"""Create MediTrackDB (if missing), apply all SQL scripts, and seed default accounts.

Usage (from MediTrack folder, venv active):  python scripts/init_db.py
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from werkzeug.security import generate_password_hash  # noqa: E402

from config import BASE_DIR, Config  # noqa: E402
from database.connection import get_connection  # noqa: E402

SQL_SCRIPTS = [
    "schema.sql",
    "indexes.sql",
    "views.sql",
    "procedures.sql",
    "triggers.sql",
    "sample_data.sql",
]


def create_database():
    conn = get_connection(database="master", autocommit=True)
    cur = conn.cursor()
    cur.execute("SELECT DB_ID(?)", Config.DB_NAME)
    if cur.fetchone()[0] is None:
        cur.execute(f"CREATE DATABASE [{Config.DB_NAME}]")
        print(f"Created database {Config.DB_NAME}")
    else:
        print(f"Database {Config.DB_NAME} already exists")
    conn.close()


def run_script(path):
    """Execute a .sql file, splitting on GO batch separators."""
    sql = path.read_text(encoding="utf-8")
    batches = [b.strip() for b in re.split(r"^\s*GO\s*$", sql, flags=re.M | re.I) if b.strip()]
    conn = get_connection(autocommit=True)
    cur = conn.cursor()
    for b in batches:
        cur.execute(b)
    conn.close()
    print(f"Applied {path.name} ({len(batches)} batches)")


def seed_roles_and_users():
    conn = get_connection()
    cur = conn.cursor()
    for name, desc in (
        ("Admin", "Full system access including users, reports, audit logs, and settings"),
        ("Pharmacist", "Scanning, OCR verification, batches, inventory, expiry alerts, and FEFO issuance"),
    ):
        cur.execute(
            "IF NOT EXISTS (SELECT 1 FROM dbo.Roles WHERE RoleName=?) "
            "INSERT INTO dbo.Roles(RoleName, Description) VALUES (?,?)",
            name, name, desc,
        )

    admin_user = os.getenv("ADMIN_USERNAME", "admin")
    admin_pass = os.getenv("ADMIN_PASSWORD")
    if not admin_pass:
        raise SystemExit("ADMIN_PASSWORD is not set in .env")

    default_users = [
        ("System Administrator", admin_user, os.getenv("ADMIN_EMAIL", "admin@meditrack.local"), admin_pass, "Admin"),
        ("Sarah Khan (Pharmacist)", "pharmacist", "pharmacist@meditrack.local",
         os.getenv("PHARMACIST_PASSWORD", "Pharma@12345"), "Pharmacist"),
    ]
    for full_name, username, email, raw_pass, role_name in default_users:
        cur.execute("SELECT 1 FROM dbo.Users WHERE Username=?", username)
        if cur.fetchone():
            print(f"User '{username}' already exists")
        else:
            cur.execute(
                "INSERT INTO dbo.Users(FullName,Username,Email,PasswordHash,RoleID) "
                "VALUES (?,?,?,?,(SELECT RoleID FROM dbo.Roles WHERE RoleName=?))",
                full_name, username, email, generate_password_hash(raw_pass), role_name,
            )
            print(f"Created {role_name.lower()} user '{username}'")

    conn.commit()
    conn.close()


if __name__ == "__main__":
    create_database()
    db_dir = BASE_DIR / "database"
    # Apply schema first so Roles/Users exist before seeding users,
    # and seed users before sample_data.sql (which references Users.UserID).
    run_script(db_dir / "schema.sql")
    seed_roles_and_users()
    for script in SQL_SCRIPTS[1:]:
        run_script(db_dir / script)
    print("Database initialization complete.")
