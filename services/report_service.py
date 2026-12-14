"""Reporting, CSV/Excel export, and Dashboard Chart.js data service."""
import csv
from io import BytesIO, StringIO

from openpyxl import Workbook

from database.connection import fetch_all

REPORT_DEFINITIONS = {
    "complete_inventory": "Complete Medicine Inventory",
    "batch_inventory": "Batch-Wise Inventory",
    "expired_medicines": "Expired Medicines",
    "near_expiry": "Near-Expiry & Critical Medicines",
    "low_stock": "Low-Stock Medicines",
    "stock_transactions": "Stock Transactions Ledger",
    "medicine_stock": "Medicine-Wise Stock Summary",
    "monthly_activity": "Monthly Inventory Activity",
}


def get_report_data(report_key: str, date_from: str = "", date_to: str = "", category_id: int | None = None) -> tuple[list[str], list[dict]]:
    """Return (columns, rows) for the requested report key."""
    if report_key == "complete_inventory":
        sql = """
            SELECT MedicineName, GenericName, Strength, DosageForm, PackSize,
                   CategoryName, ManufacturerName, TotalBatches, TotalAvailableStock, EligibleStock
            FROM dbo.vw_MedicineStockSummary
            WHERE IsActive = 1
            ORDER BY MedicineName ASC
        """
        rows = fetch_all(sql)

    elif report_key == "batch_inventory":
        sql = """
            SELECT MedicineName, CategoryName, BatchNumber, ManufacturingDate, ExpiryDate,
                   OriginalExpiryText, SupplierName, BatchStatus, ExpiryStatus,
                   QuantityReceived, AvailableQuantity, PurchasePrice, SellingPrice
            FROM dbo.vw_BatchInventoryDetails
            WHERE (? IS NULL OR CategoryID = ?)
            ORDER BY ExpiryDate ASC, MedicineName ASC
        """
        rows = fetch_all(sql, (category_id, category_id))

    elif report_key == "expired_medicines":
        rows = fetch_all(
            """
            SELECT MedicineName, CategoryName, BatchNumber, ExpiryDate, OriginalExpiryText,
                   DaysPastExpiry, BatchStatus, AvailableQuantity
            FROM dbo.vw_ExpiryAlerts
            WHERE ExpiryStatus = 'Expired'
            ORDER BY ExpiryDate ASC
            """
        )

    elif report_key == "near_expiry":
        rows = fetch_all(
            """
            SELECT MedicineName, CategoryName, BatchNumber, ExpiryDate, OriginalExpiryText,
                   DaysRemaining, ExpiryStatus, BatchStatus, AvailableQuantity
            FROM dbo.vw_ExpiryAlerts
            WHERE ExpiryStatus IN ('Critical', 'Near Expiry')
            ORDER BY ExpiryDate ASC
            """
        )

    elif report_key == "low_stock":
        rows = fetch_all(
            """
            SELECT MedicineName, Strength, CategoryName, EligibleStock, ReorderLevel
            FROM dbo.vw_LowStockMedicines
            ORDER BY EligibleStock ASC, MedicineName ASC
            """
        )

    elif report_key == "stock_transactions":
        sql = """
            SELECT t.TransactionID, CONVERT(VARCHAR(19), t.TransactionDate, 120) AS TransactionDate,
                   m.MedicineName, b.BatchNumber, t.TransactionType, t.Quantity,
                   t.Reference, t.Remarks, u.FullName AS PerformedBy
            FROM dbo.StockTransactions t
            INNER JOIN dbo.Batches b ON b.BatchID = t.BatchID
            INNER JOIN dbo.Medicines m ON m.MedicineID = b.MedicineID
            INNER JOIN dbo.Users u ON u.UserID = t.UserID
            WHERE 1=1
        """
        params = []
        if date_from:
            sql += " AND CAST(t.TransactionDate AS DATE) >= ?"
            params.append(date_from)
        if date_to:
            sql += " AND CAST(t.TransactionDate AS DATE) <= ?"
            params.append(date_to)
        sql += " ORDER BY t.TransactionDate DESC, t.TransactionID DESC"
        rows = fetch_all(sql, tuple(params))

    elif report_key == "medicine_stock":
        rows = fetch_all(
            """
            SELECT MedicineName, CategoryName, TotalBatches, TotalAvailableStock,
                   EligibleStock, EarliestEligibleExpiry, ReorderLevel
            FROM dbo.vw_MedicineStockSummary
            ORDER BY EligibleStock DESC, MedicineName ASC
            """
        )

    elif report_key == "monthly_activity":
        rows = fetch_all(
            """
            SELECT FORMAT(TransactionDate, 'yyyy-MM') AS Month,
                   TransactionType,
                   COUNT(*) AS TransactionCount,
                   SUM(ABS(Quantity)) AS TotalUnitsMoved
            FROM dbo.StockTransactions
            GROUP BY FORMAT(TransactionDate, 'yyyy-MM'), TransactionType
            ORDER BY Month DESC, TransactionType ASC
            """
        )
    else:
        raise ValueError("Unknown report type.")

    columns = list(rows[0].keys()) if rows else []
    return columns, rows


def export_csv_bytes(columns: list[str], rows: list[dict]) -> bytes:
    buf = StringIO()
    writer = csv.DictWriter(buf, fieldnames=columns)
    if columns:
        writer.writeheader()
        for r in rows:
            writer.writerow({k: ("" if v is None else str(v)) for k, v in r.items()})
    return buf.getvalue().encode("utf-8-sig")


def export_excel_bytes(title: str, columns: list[str], rows: list[dict]) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = title[:31]
    if columns:
        ws.append(columns)
        for r in rows:
            ws.append(["" if r.get(c) is None else str(r.get(c)) for c in columns])
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def get_dashboard_chart_data() -> dict:
    """Aggregate live datasets for the 4 Chart.js dashboard visualizations."""
    by_cat = fetch_all(
        """
        SELECT c.CategoryName, ISNULL(SUM(i.AvailableQuantity), 0) AS TotalStock
        FROM dbo.Categories c
        LEFT JOIN dbo.Medicines m ON m.CategoryID = c.CategoryID
        LEFT JOIN dbo.Batches b ON b.MedicineID = m.MedicineID
        LEFT JOIN dbo.Inventory i ON i.BatchID = b.BatchID
        GROUP BY c.CategoryName
        ORDER BY TotalStock DESC
        """
    )

    expiry_dist = fetch_all(
        """
        SELECT ExpiryStatus, COUNT(*) AS BatchCount
        FROM dbo.vw_BatchInventoryDetails
        GROUP BY ExpiryStatus
        """
    )
    exp_map = {r["ExpiryStatus"]: r["BatchCount"] for r in expiry_dist}

    near_top = fetch_all(
        """
        SELECT TOP 8 CONCAT(MedicineName, ' (', BatchNumber, ')') AS Label,
               AvailableQuantity, DaysRemaining
        FROM dbo.vw_ExpiryAlerts
        WHERE ExpiryStatus IN ('Critical', 'Near Expiry') AND AvailableQuantity > 0
        ORDER BY DaysRemaining ASC
        """
    )

    monthly_tx = fetch_all(
        """
        SELECT TOP 6
            FORMAT(TransactionDate, 'yyyy-MM') AS Month,
            SUM(CASE WHEN Quantity > 0 THEN Quantity ELSE 0 END) AS UnitsIn,
            SUM(CASE WHEN Quantity < 0 THEN ABS(Quantity) ELSE 0 END) AS UnitsOut
        FROM dbo.StockTransactions
        GROUP BY FORMAT(TransactionDate, 'yyyy-MM')
        ORDER BY Month ASC
        """
    )

    return {
        "stock_by_category": {
            "labels": [r["CategoryName"] for r in by_cat],
            "values": [int(r["TotalStock"]) for r in by_cat],
        },
        "expiry_breakdown": {
            "labels": ["Expired", "Critical", "Near Expiry", "Normal"],
            "values": [
                int(exp_map.get("Expired", 0)),
                int(exp_map.get("Critical", 0)),
                int(exp_map.get("Near Expiry", 0)),
                int(exp_map.get("Normal", 0)),
            ],
        },
        "near_expiry_stock": {
            "labels": [r["Label"] for r in near_top],
            "values": [int(r["AvailableQuantity"]) for r in near_top],
        },
        "monthly_transactions": {
            "labels": [r["Month"] for r in monthly_tx],
            "units_in": [int(r["UnitsIn"]) for r in monthly_tx],
            "units_out": [int(r["UnitsOut"]) for r in monthly_tx],
        },
    }
