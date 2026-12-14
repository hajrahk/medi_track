"""Expiry monitoring service: dynamic threshold calculation, alerts, and status sync."""
from database.connection import db_cursor, fetch_all, fetch_one


def get_expiry_thresholds() -> dict:
    rows = fetch_all(
        "SELECT SettingKey, SettingValue FROM dbo.SystemSettings "
        "WHERE SettingKey IN ('EXPIRY_CRITICAL_DAYS', 'EXPIRY_NEAR_DAYS')"
    )
    mapping = {r["SettingKey"]: int(r["SettingValue"]) for r in rows if str(r["SettingValue"]).isdigit()}
    return {
        "critical_days": mapping.get("EXPIRY_CRITICAL_DAYS", 30),
        "near_days": mapping.get("EXPIRY_NEAR_DAYS", 90),
    }


def get_expiry_summary() -> dict:
    row = fetch_one(
        """
        SELECT
            SUM(CASE WHEN ExpiryStatus = 'Expired' THEN 1 ELSE 0 END) AS expired_count,
            SUM(CASE WHEN ExpiryStatus = 'Critical' THEN 1 ELSE 0 END) AS critical_count,
            SUM(CASE WHEN ExpiryStatus = 'Near Expiry' THEN 1 ELSE 0 END) AS near_expiry_count,
            SUM(CASE WHEN ExpiryStatus = 'Normal' THEN 1 ELSE 0 END) AS normal_count,
            ISNULL(SUM(CASE WHEN ExpiryStatus = 'Expired' THEN AvailableQuantity ELSE 0 END), 0) AS expired_units,
            ISNULL(SUM(CASE WHEN ExpiryStatus IN ('Critical', 'Near Expiry') THEN AvailableQuantity ELSE 0 END), 0) AS near_units
        FROM dbo.vw_BatchInventoryDetails
        """
    )
    return row or {
        "expired_count": 0, "critical_count": 0, "near_expiry_count": 0,
        "normal_count": 0, "expired_units": 0, "near_units": 0,
    }


def get_expiry_alerts(status_filter: str = "", search: str = "", sort_by: str = "expiry_asc") -> list[dict]:
    sql = """
        SELECT
            BatchID, MedicineID, MedicineName, Strength, DosageForm, CategoryName,
            BatchNumber, ExpiryDate, OriginalExpiryText, BatchStatus,
            AvailableQuantity, DaysRemaining,
            CASE WHEN DaysRemaining < 0 THEN ABS(DaysRemaining) ELSE 0 END AS DaysPastExpiry,
            ExpiryStatus, IsRecalled
        FROM dbo.vw_BatchInventoryDetails
        WHERE 1=1
    """
    params = []
    if status_filter in ("Expired", "Critical", "Near Expiry", "Normal"):
        sql += " AND ExpiryStatus = ?"
        params.append(status_filter)
    else:
        sql += " AND ExpiryStatus IN ('Expired', 'Critical', 'Near Expiry')"

    if search:
        sql += " AND (MedicineName LIKE ? OR BatchNumber LIKE ? OR CategoryName LIKE ?)"
        like = f"%{search.strip()}%"
        params.extend([like, like, like])

    order_map = {
        "expiry_asc": "ExpiryDate ASC, MedicineName ASC",
        "expiry_desc": "ExpiryDate DESC, MedicineName ASC",
        "qty_desc": "AvailableQuantity DESC, ExpiryDate ASC",
        "name_asc": "MedicineName ASC, ExpiryDate ASC",
    }
    sql += f" ORDER BY {order_map.get(sort_by, 'ExpiryDate ASC, MedicineName ASC')}"
    return fetch_all(sql, tuple(params))


def sync_expired_batch_statuses(user_id: int | None = None) -> int:
    """Mark any Active batch whose ExpiryDate has passed as 'Expired'."""
    with db_cursor() as cur:
        cur.execute(
            """
            UPDATE dbo.Batches
            SET BatchStatus = 'Expired'
            WHERE BatchStatus = 'Active' AND ExpiryDate < CAST(GETDATE() AS DATE)
            """
        )
        updated = cur.rowcount
        if updated > 0 and user_id:
            cur.execute(
                "INSERT INTO dbo.AuditLogs (UserID, Action, EntityType, EntityID, Details) VALUES (?, ?, ?, ?, ?)",
                (user_id, "Expired Status Sync", "Batch", None, f"Marked {updated} expired batch(es) as Expired."),
            )
    return updated
