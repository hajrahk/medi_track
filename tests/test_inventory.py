"""Tests for Milestone 6: Medicine catalogue, batch creation, and inventory operations."""
import os
import re

import pytest

from app import create_app
from database.connection import db_cursor, fetch_one
from services.inventory_service import adjust_or_return_stock, receive_stock
from services.medicine_service import create_batch, create_medicine


def _extract_csrf(html: str) -> str:
    match = re.search(r'name="csrf_token"\s+value="([^"]+)"', html)
    assert match, "CSRF token not found"
    return match.group(1)


def test_medicine_batch_and_inventory_lifecycle():
    admin = fetch_one("SELECT TOP 1 UserID FROM dbo.Users ORDER BY UserID")
    cat = fetch_one("SELECT TOP 1 CategoryID FROM dbo.Categories ORDER BY CategoryID")
    mfg = fetch_one("SELECT TOP 1 ManufacturerID FROM dbo.Manufacturers ORDER BY ManufacturerID")

    med_id = None
    batch_id = None
    try:
        med_id = create_medicine(
            {
                "medicine_name": "PytestMed Temp",
                "generic_name": "Test Compound",
                "strength": "250mg",
                "dosage_form": "Tablet",
                "pack_size": "20 Tablets",
                "category_id": str(cat["CategoryID"]),
                "manufacturer_id": str(mfg["ManufacturerID"]),
            },
            user_id=admin["UserID"],
        )
        batch_id = create_batch(
            med_id,
            {
                "batch_number": "PYT-1001",
                "manufacturing_date": "01/2026",
                "expiry_date": "12/2028",
                "quantity_received": "30",
                "reorder_level": "10",
                "purchase_price": "100.00",
                "selling_price": "135.00",
            },
            user_id=admin["UserID"],
        )

        # Duplicate batch blocked
        with pytest.raises(ValueError, match="already exists"):
            create_batch(
                med_id,
                {"batch_number": "PYT-1001", "expiry_date": "12/2028", "quantity_received": "5"},
                user_id=admin["UserID"],
            )

        # Receive +20 -> 50
        receive_stock(batch_id, admin["UserID"], 20, "PO-PYT", "Restock")
        inv = fetch_one("SELECT QuantityReceived, AvailableQuantity FROM dbo.Inventory WHERE BatchID = ?", (batch_id,))
        assert inv["QuantityReceived"] == 50 and inv["AvailableQuantity"] == 50

        # Adjust -15 -> 35
        adjust_or_return_stock(batch_id, admin["UserID"], "Stock Adjustment", -15, "ADJ-PYT", "Damaged strips")
        inv = fetch_one("SELECT AvailableQuantity FROM dbo.Inventory WHERE BatchID = ?", (batch_id,))
        assert inv["AvailableQuantity"] == 35

        # Prevent negative inventory (-40 when 35 available)
        with pytest.raises(ValueError, match="Cannot reduce stock"):
            adjust_or_return_stock(batch_id, admin["UserID"], "Stock Adjustment", -40, "ADJ-BAD", "Over-subtract")

        # Return +5 -> 40
        adjust_or_return_stock(batch_id, admin["UserID"], "Stock Returned", 5, "RET-PYT", "Customer return")
        inv = fetch_one("SELECT AvailableQuantity FROM dbo.Inventory WHERE BatchID = ?", (batch_id,))
        assert inv["AvailableQuantity"] == 40
    finally:
        with db_cursor() as cur:
            if batch_id:
                cur.execute("DELETE FROM dbo.AuditLogs WHERE EntityType = 'Batch' AND EntityID = ?", (batch_id,))
                cur.execute("DELETE FROM dbo.StockTransactions WHERE BatchID = ?", (batch_id,))
                cur.execute("DELETE FROM dbo.Inventory WHERE BatchID = ?", (batch_id,))
                cur.execute("DELETE FROM dbo.Batches WHERE BatchID = ?", (batch_id,))
            if med_id:
                cur.execute("DELETE FROM dbo.AuditLogs WHERE EntityType = 'Medicine' AND EntityID = ?", (med_id,))
                cur.execute("DELETE FROM dbo.Medicines WHERE MedicineID = ?", (med_id,))


def test_medicine_and_inventory_routes_accessible():
    app = create_app()
    app.config["TESTING"] = True
    with app.test_client() as client:
        token = _extract_csrf(client.get("/login").get_data(as_text=True))
        client.post(
            "/login",
            data={"csrf_token": token, "username": "pharmacist",
                  "password": os.getenv("PHARMACIST_PASSWORD", "Pharma@12345")},
        )
        assert client.get("/medicines").status_code == 200
        assert client.get("/medicines/add").status_code == 200
        assert client.get("/inventory").status_code == 200
        med = fetch_one("SELECT TOP 1 MedicineID FROM dbo.Medicines")
        assert client.get(f"/medicines/{med['MedicineID']}").status_code == 200
        batch = fetch_one("SELECT TOP 1 BatchID FROM dbo.Batches")
        assert client.get(f"/inventory/batch/{batch['BatchID']}").status_code == 200
