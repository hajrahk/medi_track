"""FEFO (First Expiry, First Out) stock recommendation and atomic issuance service."""
from database.connection import db_cursor, fetch_all


def get_eligible_batches(medicine_id: int) -> list[dict]:
    """Return only eligible (Active, non-expired, non-recalled, stock > 0) batches in FEFO order."""
    return fetch_all(
        """
        SELECT BatchID, MedicineID, MedicineName, Strength, DosageForm,
               BatchNumber, ExpiryDate, OriginalExpiryText, AvailableQuantity,
               SellingPrice, DaysRemaining, ExpiryStatus
        FROM dbo.vw_FEFOEligibleBatches
        WHERE MedicineID = ?
        ORDER BY ExpiryDate ASC, BatchID ASC
        """,
        (medicine_id,),
    )


def get_ineligible_batches(medicine_id: int) -> list[dict]:
    """Return expired, recalled, quarantined, or depleted batches so staff see why they are blocked."""
    return fetch_all(
        """
        SELECT BatchID, BatchNumber, ExpiryDate, BatchStatus, ExpiryStatus,
               AvailableQuantity, IsRecalled
        FROM dbo.vw_BatchInventoryDetails
        WHERE MedicineID = ?
          AND NOT (
              BatchStatus = 'Active'
              AND IsRecalled = 0
              AND ExpiryDate >= CAST(GETDATE() AS DATE)
              AND AvailableQuantity > 0
          )
        ORDER BY ExpiryDate ASC
        """,
        (medicine_id,),
    )


def preview_fefo_allocation(medicine_id: int, requested_qty: int) -> dict:
    """Calculate the FEFO batch allocation plan without modifying database stock."""
    eligible = get_eligible_batches(medicine_id)
    total_eligible = sum(b["AvailableQuantity"] for b in eligible)
    plan = []
    remaining = max(0, int(requested_qty))

    for b in eligible:
        if remaining <= 0:
            break
        take = min(b["AvailableQuantity"], remaining)
        plan.append({
            "BatchID": b["BatchID"],
            "BatchNumber": b["BatchNumber"],
            "ExpiryDate": str(b["ExpiryDate"]),
            "DaysRemaining": b["DaysRemaining"],
            "ExpiryStatus": b["ExpiryStatus"],
            "AvailableQuantity": b["AvailableQuantity"],
            "AllocatedQty": take,
        })
        remaining -= take

    return {
        "eligible_batches": eligible,
        "total_eligible": total_eligible,
        "requested_qty": requested_qty,
        "can_fulfill": requested_qty > 0 and total_eligible >= requested_qty,
        "shortfall": max(0, requested_qty - total_eligible),
        "plan": plan,
    }


def issue_stock_fefo(
    medicine_id: int,
    user_id: int,
    quantity: int,
    reference: str = "",
    remarks: str = "",
) -> list[dict]:
    """Issue stock atomically across one or more eligible batches via dbo.sp_IssueStockFEFO."""
    if quantity <= 0:
        raise ValueError("Issue quantity must be greater than zero.")

    preview = preview_fefo_allocation(medicine_id, quantity)
    if not preview["can_fulfill"]:
        raise ValueError(
            f"Insufficient eligible stock. Requested {quantity}, but only {preview['total_eligible']} "
            f"non-expired, non-recalled unit(s) are available."
        )

    with db_cursor() as cur:
        cur.execute(
            "EXEC dbo.sp_IssueStockFEFO @MedicineID=?, @UserID=?, @Quantity=?, @Reference=?, @Remarks=?",
            (medicine_id, user_id, quantity, reference or None, remarks or None),
        )
        cols = [c[0] for c in cur.description]
        allocations = [dict(zip(cols, row)) for row in cur.fetchall()]
    return allocations
