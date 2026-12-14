"""Database schema, constraints, views, stored procedures, triggers, and auth tests."""
import os
import re

import pyodbc
import pytest

from app import create_app
from database.connection import check_connection, fetch_all, fetch_one, get_connection


@pytest.fixture
def client():
    app = create_app()
    app.config["TESTING"] = True
    with app.test_client() as client:
        yield client


def _extract_csrf(html: str) -> str:
    match = re.search(r'name="csrf_token"\s+value="([^"]+)"', html)
    assert match, "CSRF token not found in form"
    return match.group(1)


# --- Milestone 1: Connection & Auth ---

def test_sql_server_connection():
    ok, msg = check_connection()
    assert ok, f"Database connection failed: {msg}"
    assert "MediTrackDB" in msg


def test_roles_and_users_seeded():
    roles = fetch_one("SELECT COUNT(*) AS cnt FROM dbo.Roles")
    assert roles["cnt"] >= 2
    for uname in (os.getenv("ADMIN_USERNAME", "admin"), "pharmacist"):
        user = fetch_one("SELECT Username, IsActive FROM dbo.Users WHERE Username = ?", (uname,))
        assert user is not None and user["IsActive"] == 1


def test_unauthenticated_redirects_to_login(client):
    resp = client.get("/")
    assert resp.status_code == 302
    assert "/login" in resp.headers["Location"]


def test_csrf_enforced_on_login(client):
    resp = client.post("/login", data={"username": "admin", "password": "wrong"})
    assert resp.status_code == 400


def test_login_dashboard_and_logout(client):
    login_page = client.get("/login")
    assert login_page.status_code == 200
    token = _extract_csrf(login_page.get_data(as_text=True))

    bad = client.post(
        "/login",
        data={"csrf_token": token, "username": "admin", "password": "wrong-password"},
        follow_redirects=True,
    )
    assert b"Invalid username or password" in bad.data

    admin_user = os.getenv("ADMIN_USERNAME", "admin")
    admin_pass = os.getenv("ADMIN_PASSWORD", "Admin@12345")
    resp = client.post(
        "/login",
        data={"csrf_token": token, "username": admin_user, "password": admin_pass},
        follow_redirects=True,
    )
    assert resp.status_code == 200
    body = resp.get_data(as_text=True)
    assert "Connected to MediTrackDB" in body

    logout_token = _extract_csrf(body)
    out = client.post("/logout", data={"csrf_token": logout_token}, follow_redirects=True)
    assert out.status_code == 200
    assert b"You have been signed out." in out.data


# --- Milestone 2: Schema, Constraints, Views, Procedures, Triggers ---

def test_all_required_tables_exist():
    expected = {
        "Roles", "Users", "Categories", "Manufacturers", "Suppliers",
        "Medicines", "Batches", "Inventory", "MedicineImages", "OCRResults",
        "StockTransactions", "MedicineRecalls", "RecallBatches", "AuditLogs",
        "SystemSettings",
    }
    rows = fetch_all("SELECT TABLE_NAME FROM INFORMATION_SCHEMA.TABLES WHERE TABLE_TYPE = 'BASE TABLE'")
    actual = {r["TABLE_NAME"] for r in rows}
    assert expected.issubset(actual), f"Missing tables: {expected - actual}"


def test_sample_data_populated():
    meds = fetch_one("SELECT COUNT(*) AS cnt FROM dbo.Medicines")["cnt"]
    batches = fetch_one("SELECT COUNT(*) AS cnt FROM dbo.Batches")["cnt"]
    inv = fetch_one("SELECT COUNT(*) AS cnt FROM dbo.Inventory")["cnt"]
    assert meds >= 8
    assert batches >= 14
    assert inv == batches


def test_recall_trigger_marked_batch_recalled():
    row = fetch_one("SELECT BatchStatus FROM dbo.Batches WHERE BatchNumber = 'AZM-609'")
    assert row is not None
    assert row["BatchStatus"] == "Recalled"


def test_duplicate_batch_constraint_enforced():
    med = fetch_one("SELECT MedicineID FROM dbo.Medicines WHERE MedicineName = 'Panadol Extra'")
    conn = get_connection()
    try:
        cur = conn.cursor()
        with pytest.raises(pyodbc.IntegrityError):
            cur.execute(
                "INSERT INTO dbo.Batches (MedicineID, BatchNumber, ExpiryDate) VALUES (?, ?, '2029-01-01')",
                med["MedicineID"], "PAN-2502",
            )
    finally:
        conn.rollback()
        conn.close()


def test_invalid_mfg_after_expiry_rejected():
    med = fetch_one("SELECT MedicineID FROM dbo.Medicines WHERE MedicineName = 'Panadol Extra'")
    conn = get_connection()
    try:
        cur = conn.cursor()
        with pytest.raises(pyodbc.IntegrityError):
            cur.execute(
                "INSERT INTO dbo.Batches (MedicineID, BatchNumber, ManufacturingDate, ExpiryDate) "
                "VALUES (?, 'TEST-BAD-DATE', '2028-06-01', '2027-06-01')",
                med["MedicineID"],
            )
    finally:
        conn.rollback()
        conn.close()


def test_negative_inventory_rejected():
    batch = fetch_one("SELECT TOP 1 BatchID FROM dbo.Inventory")
    conn = get_connection()
    try:
        cur = conn.cursor()
        with pytest.raises(pyodbc.IntegrityError):
            cur.execute("UPDATE dbo.Inventory SET AvailableQuantity = -5 WHERE BatchID = ?", batch["BatchID"])
    finally:
        conn.rollback()
        conn.close()


def test_expiry_alerts_view_classifies_statuses():
    rows = fetch_all("SELECT ExpiryStatus, COUNT(*) AS cnt FROM dbo.vw_ExpiryAlerts GROUP BY ExpiryStatus")
    statuses = {r["ExpiryStatus"]: r["cnt"] for r in rows}
    assert statuses.get("Expired", 0) >= 2
    assert statuses.get("Critical", 0) >= 2
    assert statuses.get("Near Expiry", 0) >= 2


def test_fefo_view_excludes_expired_and_recalled_and_orders_earliest_first():
    rows = fetch_all(
        "SELECT BatchNumber, ExpiryDate FROM dbo.vw_FEFOEligibleBatches "
        "WHERE MedicineName = 'Panadol Extra' ORDER BY ExpiryDate ASC, BatchID ASC"
    )
    batch_nums = [r["BatchNumber"] for r in rows]
    assert "PAN-2401" not in batch_nums  # Expired must be excluded
    assert batch_nums == ["PAN-2502", "PAN-2508", "PAN-2603"]

    recalled = fetch_all("SELECT BatchNumber FROM dbo.vw_FEFOEligibleBatches WHERE BatchNumber = 'AZM-609'")
    assert recalled == []


def test_low_stock_and_summary_views():
    low = fetch_all("SELECT MedicineName FROM dbo.vw_LowStockMedicines")
    low_names = {r["MedicineName"] for r in low}
    assert "Rigix" in low_names
    assert "Disprin" in low_names

    summary = fetch_one("SELECT TotalBatches, TotalAvailableStock FROM dbo.vw_MedicineStockSummary WHERE MedicineName = 'Panadol Extra'")
    assert summary["TotalBatches"] == 4
    assert summary["TotalAvailableStock"] > 0


def test_stored_procedure_expiry_report():
    rows = fetch_all("EXEC dbo.sp_GetExpiryReport @StatusFilter = ?", ("Critical",))
    assert len(rows) >= 2
    assert all(r["ExpiryStatus"] == "Critical" for r in rows)


def test_stored_procedure_fefo_rejects_excess_quantity_and_rolls_back():
    med = fetch_one("SELECT MedicineID FROM dbo.Medicines WHERE MedicineName = 'Panadol Extra'")
    user = fetch_one("SELECT TOP 1 UserID FROM dbo.Users ORDER BY UserID")
    before = fetch_one(
        "SELECT SUM(AvailableQuantity) AS total FROM dbo.Inventory i "
        "JOIN dbo.Batches b ON b.BatchID = i.BatchID WHERE b.MedicineID = ?",
        (med["MedicineID"],),
    )["total"]

    conn = get_connection()
    try:
        cur = conn.cursor()
        with pytest.raises(pyodbc.Error):
            cur.execute(
                "EXEC dbo.sp_IssueStockFEFO @MedicineID=?, @UserID=?, @Quantity=?",
                med["MedicineID"], user["UserID"], 999999,
            )
    finally:
        conn.close()

    after = fetch_one(
        "SELECT SUM(AvailableQuantity) AS total FROM dbo.Inventory i "
        "JOIN dbo.Batches b ON b.BatchID = i.BatchID WHERE b.MedicineID = ?",
        (med["MedicineID"],),
    )["total"]
    assert after == before
