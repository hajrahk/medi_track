"""End-to-end tests for Recalls, Reports (CSV/Excel), Dashboard Charts, and Role-Based Access Control."""
from datetime import date, timedelta
import os
import re

import pytest

from app import create_app
from database.connection import db_cursor, fetch_one
from services.fefo_service import get_eligible_batches, issue_stock_fefo
from services.medicine_service import create_batch, create_medicine
from services.recall_service import create_recall, update_recall_status
from services.report_service import REPORT_DEFINITIONS, get_report_data


def _extract_csrf(html: str) -> str:
    match = re.search(r'name="csrf_token"\s+value="([^"]+)"', html)
    assert match, "CSRF token not found"
    return match.group(1)


def _login(client, username, password):
    token = _extract_csrf(client.get("/login").get_data(as_text=True))
    resp = client.post(
        "/login",
        data={"csrf_token": token, "username": username, "password": password},
        follow_redirects=True,
    )
    assert resp.status_code == 200


def test_recall_quarantines_batch_and_blocks_fefo():
    admin = fetch_one("SELECT TOP 1 UserID FROM dbo.Users ORDER BY UserID")
    cat = fetch_one("SELECT TOP 1 CategoryID FROM dbo.Categories ORDER BY CategoryID")
    mfg = fetch_one("SELECT TOP 1 ManufacturerID FROM dbo.Manufacturers ORDER BY ManufacturerID")

    med_id = None
    batch_id = None
    recall_id = None
    try:
        med_id = create_medicine(
            {
                "medicine_name": "Recall Test Med",
                "strength": "50mg",
                "dosage_form": "Tablet",
                "category_id": str(cat["CategoryID"]),
                "manufacturer_id": str(mfg["ManufacturerID"]),
            },
            user_id=admin["UserID"],
        )
        batch_id = create_batch(
            med_id,
            {
                "batch_number": "RCL-TEST-1",
                "expiry_date": (date.today() + timedelta(days=200)).isoformat(),
                "quantity_received": "40",
            },
            user_id=admin["UserID"],
        )
        assert len(get_eligible_batches(med_id)) == 1

        # Create recall -> batch must be marked Recalled and excluded from FEFO
        recall_id = create_recall("Test Recall", "Packaging defect", [batch_id], admin["UserID"])
        assert fetch_one("SELECT BatchStatus FROM dbo.Batches WHERE BatchID=?", (batch_id,))["BatchStatus"] == "Recalled"
        assert get_eligible_batches(med_id) == []

        with pytest.raises(ValueError, match="Insufficient eligible stock"):
            issue_stock_fefo(med_id, admin["UserID"], 5)

        # Cancelling recall restores batch to Active
        update_recall_status(recall_id, "Cancelled", admin["UserID"])
        assert fetch_one("SELECT BatchStatus FROM dbo.Batches WHERE BatchID=?", (batch_id,))["BatchStatus"] == "Active"
        assert len(get_eligible_batches(med_id)) == 1
    finally:
        with db_cursor() as cur:
            if recall_id:
                cur.execute("DELETE FROM dbo.AuditLogs WHERE EntityType = 'MedicineRecall' AND EntityID = ?", (recall_id,))
                cur.execute("DELETE FROM dbo.RecallBatches WHERE RecallID = ?", (recall_id,))
                cur.execute("DELETE FROM dbo.MedicineRecalls WHERE RecallID = ?", (recall_id,))
            if batch_id:
                cur.execute("DELETE FROM dbo.AuditLogs WHERE EntityType = 'Batch' AND EntityID = ?", (batch_id,))
                cur.execute("DELETE FROM dbo.StockTransactions WHERE BatchID = ?", (batch_id,))
                cur.execute("DELETE FROM dbo.Inventory WHERE BatchID = ?", (batch_id,))
                cur.execute("DELETE FROM dbo.Batches WHERE BatchID = ?", (batch_id,))
            if med_id:
                cur.execute("DELETE FROM dbo.AuditLogs WHERE EntityType = 'Medicine' AND EntityID = ?", (med_id,))
                cur.execute("DELETE FROM dbo.Medicines WHERE MedicineID = ?", (med_id,))


def test_all_reports_and_exports_work():
    for key in REPORT_DEFINITIONS:
        cols, rows = get_report_data(key)
        assert isinstance(cols, list) and isinstance(rows, list)

    app = create_app()
    app.config["TESTING"] = True
    with app.test_client() as client:
        _login(client, os.getenv("ADMIN_USERNAME", "admin"), os.getenv("ADMIN_PASSWORD", "Admin@12345"))
        assert client.get("/reports").status_code == 200

        csv_resp = client.get("/reports/export/csv?type=batch_inventory")
        assert csv_resp.status_code == 200
        assert "text/csv" in csv_resp.content_type
        assert b"BatchNumber" in csv_resp.data

        xlsx_resp = client.get("/reports/export/xlsx?type=batch_inventory")
        assert xlsx_resp.status_code == 200
        assert "spreadsheetml" in xlsx_resp.content_type
        assert xlsx_resp.data[:2] == b"PK"  # Valid ZIP/XLSX header

        charts_resp = client.get("/api/dashboard/charts")
        assert charts_resp.status_code == 200
        payload = charts_resp.get_json()
        assert "stock_by_category" in payload
        assert "expiry_breakdown" in payload
        assert "near_expiry_stock" in payload
        assert "monthly_transactions" in payload


def test_role_based_access_control():
    app = create_app()
    app.config["TESTING"] = True

    # Pharmacist cannot access Admin-only routes (/users, /settings)
    with app.test_client() as client:
        _login(client, "pharmacist", os.getenv("PHARMACIST_PASSWORD", "Pharma@12345"))
        assert client.get("/users").status_code == 403
        assert client.get("/settings").status_code == 403
        # Pharmacist CAN access operational modules
        for path in ("/", "/medicines", "/scan", "/inventory", "/expiry-alerts", "/stock-issuance", "/recalls", "/reports"):
            assert client.get(path).status_code == 200, f"Pharmacist blocked on {path}"

    # Admin CAN access /users and /settings
    with app.test_client() as client:
        _login(client, os.getenv("ADMIN_USERNAME", "admin"), os.getenv("ADMIN_PASSWORD", "Admin@12345"))
        assert client.get("/users").status_code == 200
        assert client.get("/settings").status_code == 200
