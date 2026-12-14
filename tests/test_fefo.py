"""Tests for Milestone 7: Expiry monitoring and multi-batch FEFO issuance."""
from datetime import date, timedelta

import pytest

from database.connection import db_cursor, fetch_one
from services.expiry_service import get_expiry_alerts, get_expiry_summary
from services.fefo_service import issue_stock_fefo, preview_fefo_allocation
from services.medicine_service import create_batch, create_medicine


def test_expiry_summary_and_alerts():
    summary = get_expiry_summary()
    assert summary["expired_count"] >= 2
    assert summary["critical_count"] >= 2
    alerts = get_expiry_alerts(status_filter="Expired")
    assert len(alerts) >= 2
    assert all(a["DaysPastExpiry"] > 0 for a in alerts)


def test_fefo_multi_batch_issuance_and_expired_exclusion():
    admin = fetch_one("SELECT TOP 1 UserID FROM dbo.Users ORDER BY UserID")
    cat = fetch_one("SELECT TOP 1 CategoryID FROM dbo.Categories ORDER BY CategoryID")
    mfg = fetch_one("SELECT TOP 1 ManufacturerID FROM dbo.Manufacturers ORDER BY ManufacturerID")

    today = date.today()
    med_id = None
    batch_ids = []
    try:
        med_id = create_medicine(
            {
                "medicine_name": "FEFO Test Med",
                "strength": "100mg",
                "dosage_form": "Tablet",
                "category_id": str(cat["CategoryID"]),
                "manufacturer_id": str(mfg["ManufacturerID"]),
            },
            user_id=admin["UserID"],
        )
        # Batch 1: Expired (must be ignored by FEFO)
        b_exp = create_batch(
            med_id,
            {"batch_number": "FEFO-EXP", "expiry_date": (today - timedelta(days=10)).isoformat(), "quantity_received": "50"},
            user_id=admin["UserID"],
        )
        # Batch 2: Earliest eligible (20 units, expires in 25 days)
        b_first = create_batch(
            med_id,
            {"batch_number": "FEFO-1ST", "expiry_date": (today + timedelta(days=25)).isoformat(), "quantity_received": "20"},
            user_id=admin["UserID"],
        )
        # Batch 3: Second eligible (40 units, expires in 120 days)
        b_second = create_batch(
            med_id,
            {"batch_number": "FEFO-2ND", "expiry_date": (today + timedelta(days=120)).isoformat(), "quantity_received": "40"},
            user_id=admin["UserID"],
        )
        batch_ids = [b_exp, b_first, b_second]

        # Preview 30 units -> must split 20 from FEFO-1ST + 10 from FEFO-2ND, skipping FEFO-EXP
        preview = preview_fefo_allocation(med_id, 30)
        assert preview["can_fulfill"] is True
        assert preview["total_eligible"] == 60
        assert [(p["BatchNumber"], p["AllocatedQty"]) for p in preview["plan"]] == [
            ("FEFO-1ST", 20),
            ("FEFO-2ND", 10),
        ]

        # Execute FEFO issuance of 30 units
        allocs = issue_stock_fefo(med_id, admin["UserID"], 30, reference="RX-TEST")
        assert [(a["BatchNumber"], a["IssuedQty"]) for a in allocs] == [
            ("FEFO-1ST", 20),
            ("FEFO-2ND", 10),
        ]

        # Verify FEFO-1ST is depleted (0), FEFO-2ND has 30, FEFO-EXP untouched at 50
        assert fetch_one("SELECT AvailableQuantity FROM dbo.Inventory WHERE BatchID=?", (b_first,))["AvailableQuantity"] == 0
        assert fetch_one("SELECT BatchStatus FROM dbo.Batches WHERE BatchID=?", (b_first,))["BatchStatus"] == "Depleted"
        assert fetch_one("SELECT AvailableQuantity FROM dbo.Inventory WHERE BatchID=?", (b_second,))["AvailableQuantity"] == 30
        assert fetch_one("SELECT AvailableQuantity FROM dbo.Inventory WHERE BatchID=?", (b_exp,))["AvailableQuantity"] == 50

        # Requesting 40 more when only 30 eligible remain must fail (expired batch must NOT be used)
        with pytest.raises(ValueError, match="Insufficient eligible stock"):
            issue_stock_fefo(med_id, admin["UserID"], 40)
    finally:
        with db_cursor() as cur:
            for bid in batch_ids:
                cur.execute("DELETE FROM dbo.AuditLogs WHERE EntityType = 'Batch' AND EntityID = ?", (bid,))
                cur.execute("DELETE FROM dbo.StockTransactions WHERE BatchID = ?", (bid,))
                cur.execute("DELETE FROM dbo.Inventory WHERE BatchID = ?", (bid,))
                cur.execute("DELETE FROM dbo.Batches WHERE BatchID = ?", (bid,))
            if med_id:
                cur.execute("DELETE FROM dbo.AuditLogs WHERE EntityType = 'Medicine' AND EntityID = ?", (med_id,))
                cur.execute("DELETE FROM dbo.Medicines WHERE MedicineID = ?", (med_id,))


def test_fefo_blocks_quarantined_batch():
    from services.inventory_service import adjust_or_return_stock
    from services.fefo_service import get_eligible_batches

    admin = fetch_one("SELECT TOP 1 UserID FROM dbo.Users ORDER BY UserID")
    cat = fetch_one("SELECT TOP 1 CategoryID FROM dbo.Categories ORDER BY CategoryID")
    mfg = fetch_one("SELECT TOP 1 ManufacturerID FROM dbo.Manufacturers ORDER BY ManufacturerID")

    med_id = None
    batch_id = None
    try:
        med_id = create_medicine(
            {
                "medicine_name": "Quarantine FEFO Med",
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
                "batch_number": "QRN-TEST-1",
                "expiry_date": (date.today() + timedelta(days=180)).isoformat(),
                "quantity_received": "30",
            },
            user_id=admin["UserID"],
        )
        assert len(get_eligible_batches(med_id)) == 1

        # Quarantine batch via inventory adjustment -> BatchStatus becomes 'Quarantined'
        adjust_or_return_stock(batch_id, admin["UserID"], "Stock Quarantined", -5, "QRN-01", "Damaged seal")
        assert fetch_one("SELECT BatchStatus FROM dbo.Batches WHERE BatchID=?", (batch_id,))["BatchStatus"] == "Quarantined"
        assert get_eligible_batches(med_id) == []

        with pytest.raises(ValueError, match="Insufficient eligible stock"):
            issue_stock_fefo(med_id, admin["UserID"], 1)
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
