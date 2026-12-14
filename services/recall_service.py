"""Medicine recall and batch quarantine service."""
from database.connection import db_cursor, fetch_all, fetch_one


def list_recalls() -> list[dict]:
    recalls = fetch_all(
        """
        SELECT r.RecallID, r.RecallTitle, r.Description, r.RecallDate, r.RecallStatus,
               u.FullName AS CreatedByName
        FROM dbo.MedicineRecalls r
        INNER JOIN dbo.Users u ON u.UserID = r.CreatedBy
        ORDER BY r.RecallDate DESC, r.RecallID DESC
        """
    )
    for r in recalls:
        r["batches"] = fetch_all(
            """
            SELECT b.BatchID, b.BatchNumber, m.MedicineName, b.ExpiryDate, b.BatchStatus,
                   ISNULL(i.AvailableQuantity, 0) AS AvailableQuantity
            FROM dbo.RecallBatches rb
            INNER JOIN dbo.Batches b ON b.BatchID = rb.BatchID
            INNER JOIN dbo.Medicines m ON m.MedicineID = b.MedicineID
            LEFT JOIN dbo.Inventory i ON i.BatchID = b.BatchID
            WHERE rb.RecallID = ?
            ORDER BY m.MedicineName, b.BatchNumber
            """,
            (r["RecallID"],),
        )
    return recalls


def get_selectable_batches() -> list[dict]:
    return fetch_all(
        """
        SELECT BatchID, MedicineName, BatchNumber, ExpiryDate, BatchStatus, AvailableQuantity
        FROM dbo.vw_BatchInventoryDetails
        ORDER BY MedicineName ASC, ExpiryDate ASC
        """
    )


def create_recall(title: str, description: str, batch_ids: list[int], user_id: int) -> int:
    title = (title or "").strip()
    if not title:
        raise ValueError("Recall title is required.")
    unique_batches = sorted({int(b) for b in batch_ids if str(b).isdigit()})
    if not unique_batches:
        raise ValueError("Select at least one affected batch.")

    with db_cursor() as cur:
        cur.execute(
            """
            INSERT INTO dbo.MedicineRecalls (RecallTitle, Description, RecallStatus, CreatedBy)
            OUTPUT INSERTED.RecallID
            VALUES (?, ?, 'Active', ?)
            """,
            (title, (description or "").strip() or None, user_id),
        )
        recall_id = cur.fetchone()[0]

        for bid in unique_batches:
            cur.execute("INSERT INTO dbo.RecallBatches (RecallID, BatchID) VALUES (?, ?)", (recall_id, bid))
            cur.execute("UPDATE dbo.Batches SET BatchStatus = 'Recalled' WHERE BatchID = ?", (bid,))

        cur.execute(
            "INSERT INTO dbo.AuditLogs (UserID, Action, EntityType, EntityID, Details) VALUES (?, ?, ?, ?, ?)",
            (user_id, "Recall Created", "MedicineRecall", recall_id,
             f"Recall '{title}' affecting {len(unique_batches)} batch(es)."),
        )
    return recall_id


def update_recall_status(recall_id: int, new_status: str, user_id: int) -> None:
    if new_status not in ("Active", "Resolved", "Cancelled"):
        raise ValueError("Invalid recall status.")
    recall = fetch_one("SELECT RecallTitle FROM dbo.MedicineRecalls WHERE RecallID = ?", (recall_id,))
    if not recall:
        raise ValueError("Recall record not found.")

    with db_cursor() as cur:
        cur.execute("UPDATE dbo.MedicineRecalls SET RecallStatus = ? WHERE RecallID = ?", (new_status, recall_id))
        if new_status == "Active":
            cur.execute(
                "UPDATE b SET b.BatchStatus = 'Recalled' "
                "FROM dbo.Batches b INNER JOIN dbo.RecallBatches rb ON rb.BatchID = b.BatchID "
                "WHERE rb.RecallID = ?",
                (recall_id,),
            )
        elif new_status == "Cancelled":
            # Restore batches to Active only if not expired and not part of another active recall
            cur.execute(
                """
                UPDATE b
                SET b.BatchStatus = CASE WHEN b.ExpiryDate < CAST(GETDATE() AS DATE) THEN 'Expired' ELSE 'Active' END
                FROM dbo.Batches b
                INNER JOIN dbo.RecallBatches rb ON rb.BatchID = b.BatchID
                WHERE rb.RecallID = ?
                  AND NOT EXISTS (
                      SELECT 1 FROM dbo.RecallBatches rb2
                      INNER JOIN dbo.MedicineRecalls mr2 ON mr2.RecallID = rb2.RecallID
                      WHERE rb2.BatchID = b.BatchID AND mr2.RecallStatus = 'Active' AND mr2.RecallID <> ?
                  )
                """,
                (recall_id, recall_id),
            )
        cur.execute(
            "INSERT INTO dbo.AuditLogs (UserID, Action, EntityType, EntityID, Details) VALUES (?, ?, ?, ?, ?)",
            (user_id, f"Recall {new_status}", "MedicineRecall", recall_id,
             f"Recall '{recall['RecallTitle']}' set to {new_status}."),
        )
