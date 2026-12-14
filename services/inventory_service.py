"""Inventory management service: receive, adjust, return, quarantine, and transaction history."""
from database.connection import db_cursor, fetch_all, fetch_one


def list_inventory(search: str = "", status_filter: str = "", expiry_filter: str = "") -> list[dict]:
    sql = "SELECT * FROM dbo.vw_BatchInventoryDetails WHERE 1=1"
    params = []
    if search:
        sql += " AND (MedicineName LIKE ? OR BatchNumber LIKE ? OR ISNULL(GenericName, '') LIKE ?)"
        like = f"%{search.strip()}%"
        params.extend([like, like, like])
    if status_filter:
        sql += " AND BatchStatus = ?"
        params.append(status_filter)
    if expiry_filter:
        sql += " AND ExpiryStatus = ?"
        params.append(expiry_filter)
    sql += " ORDER BY ExpiryDate ASC, MedicineName ASC"
    return fetch_all(sql, tuple(params))


def get_batch_details(batch_id: int) -> dict | None:
    return fetch_one("SELECT * FROM dbo.vw_BatchInventoryDetails WHERE BatchID = ?", (batch_id,))


def get_batch_transactions(batch_id: int, limit: int = 50) -> list[dict]:
    return fetch_all(
        """
        SELECT TOP (?)
            t.TransactionID, t.TransactionType, t.Quantity, t.TransactionDate,
            t.Reference, t.Remarks, u.FullName AS PerformedBy
        FROM dbo.StockTransactions t
        INNER JOIN dbo.Users u ON u.UserID = t.UserID
        WHERE t.BatchID = ?
        ORDER BY t.TransactionDate DESC, t.TransactionID DESC
        """,
        (limit, batch_id),
    )


def get_recent_transactions(limit: int = 25) -> list[dict]:
    return fetch_all(
        """
        SELECT TOP (?)
            t.TransactionID, t.BatchID, t.TransactionType, t.Quantity, t.TransactionDate,
            t.Reference, t.Remarks, b.BatchNumber, m.MedicineName, u.FullName AS PerformedBy
        FROM dbo.StockTransactions t
        INNER JOIN dbo.Batches b ON b.BatchID = t.BatchID
        INNER JOIN dbo.Medicines m ON m.MedicineID = b.MedicineID
        INNER JOIN dbo.Users u ON u.UserID = t.UserID
        ORDER BY t.TransactionDate DESC, t.TransactionID DESC
        """,
        (limit,),
    )


def receive_stock(batch_id: int, user_id: int, quantity: int, reference: str = "", remarks: str = "") -> None:
    if quantity <= 0:
        raise ValueError("Quantity to receive must be greater than zero.")
    with db_cursor() as cur:
        cur.execute(
            "EXEC dbo.sp_ReceiveStock @BatchID=?, @UserID=?, @Quantity=?, @Reference=?, @Remarks=?",
            (batch_id, user_id, quantity, reference or None, remarks or None),
        )


def adjust_or_return_stock(
    batch_id: int,
    user_id: int,
    tx_type: str,
    quantity_delta: int,
    reference: str = "",
    remarks: str = "",
) -> None:
    """Apply Stock Adjustment, Stock Returned, or Stock Quarantined via transactional stored procedure."""
    if tx_type not in ("Stock Adjustment", "Stock Returned", "Stock Quarantined"):
        raise ValueError("Invalid stock transaction type.")
    if quantity_delta == 0:
        raise ValueError("Quantity change cannot be zero.")

    # Pre-check so we return a clean ValueError before hitting SQL THROW
    inv = fetch_one("SELECT AvailableQuantity FROM dbo.Inventory WHERE BatchID = ?", (batch_id,))
    if not inv:
        raise ValueError("Inventory record not found for this batch.")
    if inv["AvailableQuantity"] + quantity_delta < 0:
        raise ValueError(
            f"Cannot reduce stock by {abs(quantity_delta)}; only {inv['AvailableQuantity']} unit(s) available."
        )

    with db_cursor() as cur:
        cur.execute(
            "EXEC dbo.sp_AdjustStock @BatchID=?, @UserID=?, @TransactionType=?, "
            "@QuantityDelta=?, @Reference=?, @Remarks=?",
            (batch_id, user_id, tx_type, quantity_delta, reference or None, remarks or None),
        )
