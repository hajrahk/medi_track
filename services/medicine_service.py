"""Medicine catalogue and batch management service."""
from datetime import date
from decimal import Decimal, InvalidOperation

from database.connection import db_cursor, fetch_all, fetch_one
from image_processing.date_validator import parse_packaging_date, validate_date_order


def get_catalogue_lookups() -> dict:
    return {
        "categories": fetch_all("SELECT CategoryID, CategoryName FROM dbo.Categories ORDER BY CategoryName"),
        "manufacturers": fetch_all("SELECT ManufacturerID, ManufacturerName FROM dbo.Manufacturers ORDER BY ManufacturerName"),
        "suppliers": fetch_all("SELECT SupplierID, SupplierName FROM dbo.Suppliers ORDER BY SupplierName"),
    }


def list_medicines(search: str = "", category_id: int | None = None, include_inactive: bool = False) -> list[dict]:
    sql = """
        SELECT
            v.MedicineID, v.MedicineName, v.GenericName, v.Strength, v.DosageForm, v.PackSize,
            v.CategoryName, v.ManufacturerName, v.IsActive, v.TotalBatches,
            v.TotalAvailableStock, v.EligibleStock, v.EarliestEligibleExpiry, v.ReorderLevel,
            m.CategoryID, m.ManufacturerID
        FROM dbo.vw_MedicineStockSummary v
        INNER JOIN dbo.Medicines m ON m.MedicineID = v.MedicineID
        WHERE 1=1
    """
    params = []
    if not include_inactive:
        sql += " AND v.IsActive = 1"
    if search:
        sql += " AND (v.MedicineName LIKE ? OR ISNULL(v.GenericName, '') LIKE ? OR v.CategoryName LIKE ?)"
        like = f"%{search.strip()}%"
        params.extend([like, like, like])
    if category_id:
        sql += " AND m.CategoryID = ?"
        params.append(category_id)
    sql += " ORDER BY v.MedicineName ASC"
    return fetch_all(sql, tuple(params))


def get_medicine_by_id(medicine_id: int) -> dict | None:
    return fetch_one(
        """
        SELECT m.*, c.CategoryName, mf.ManufacturerName
        FROM dbo.Medicines m
        INNER JOIN dbo.Categories c ON c.CategoryID = m.CategoryID
        INNER JOIN dbo.Manufacturers mf ON mf.ManufacturerID = m.ManufacturerID
        WHERE m.MedicineID = ?
        """,
        (medicine_id,),
    )


def get_batches_for_medicine(medicine_id: int) -> list[dict]:
    return fetch_all(
        """
        SELECT *
        FROM dbo.vw_BatchInventoryDetails
        WHERE MedicineID = ?
        ORDER BY ExpiryDate ASC, BatchID ASC
        """,
        (medicine_id,),
    )


def create_medicine(data: dict, user_id: int) -> int:
    name = (data.get("medicine_name") or "").strip()
    if not name:
        raise ValueError("Medicine name is required.")
    cat_raw = (data.get("category_id") or "").strip()
    mfg_raw = (data.get("manufacturer_id") or "").strip()
    if not cat_raw.isdigit() or not mfg_raw.isdigit():
        raise ValueError("Category and Manufacturer are required.")

    generic = (data.get("generic_name") or "").strip() or None
    strength = (data.get("strength") or "").strip() or None
    dosage = (data.get("dosage_form") or "").strip() or None
    pack = (data.get("pack_size") or "").strip() or None
    desc = (data.get("description") or "").strip() or None

    with db_cursor() as cur:
        cur.execute(
            """
            SELECT MedicineID FROM dbo.Medicines
            WHERE LOWER(MedicineName) = LOWER(?)
              AND ISNULL(LOWER(Strength), '') = ISNULL(LOWER(?), '')
              AND ISNULL(LOWER(DosageForm), '') = ISNULL(LOWER(?), '')
            """,
            (name, strength, dosage),
        )
        if cur.fetchone():
            raise ValueError(f"Medicine '{name}' with the same strength and dosage form already exists.")

        cur.execute(
            """
            INSERT INTO dbo.Medicines
                (MedicineName, GenericName, Strength, DosageForm, PackSize, CategoryID, ManufacturerID, Description)
            OUTPUT INSERTED.MedicineID
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (name, generic, strength, dosage, pack, int(cat_raw), int(mfg_raw), desc),
        )
        med_id = cur.fetchone()[0]
        cur.execute(
            "INSERT INTO dbo.AuditLogs (UserID, Action, EntityType, EntityID, Details) VALUES (?, ?, ?, ?, ?)",
            (user_id, "Medicine Created", "Medicine", med_id, f"Created medicine '{name}'"),
        )
    return med_id


def update_medicine(medicine_id: int, data: dict, user_id: int) -> None:
    name = (data.get("medicine_name") or "").strip()
    if not name:
        raise ValueError("Medicine name is required.")
    cat_raw = (data.get("category_id") or "").strip()
    mfg_raw = (data.get("manufacturer_id") or "").strip()
    if not cat_raw.isdigit() or not mfg_raw.isdigit():
        raise ValueError("Category and Manufacturer are required.")

    generic = (data.get("generic_name") or "").strip() or None
    strength = (data.get("strength") or "").strip() or None
    dosage = (data.get("dosage_form") or "").strip() or None
    pack = (data.get("pack_size") or "").strip() or None
    desc = (data.get("description") or "").strip() or None

    with db_cursor() as cur:
        cur.execute(
            """
            UPDATE dbo.Medicines
            SET MedicineName=?, GenericName=?, Strength=?, DosageForm=?, PackSize=?,
                CategoryID=?, ManufacturerID=?, Description=?
            WHERE MedicineID=?
            """,
            (name, generic, strength, dosage, pack, int(cat_raw), int(mfg_raw), desc, medicine_id),
        )
        cur.execute(
            "INSERT INTO dbo.AuditLogs (UserID, Action, EntityType, EntityID, Details) VALUES (?, ?, ?, ?, ?)",
            (user_id, "Medicine Updated", "Medicine", medicine_id, f"Updated medicine '{name}'"),
        )


def toggle_medicine_active(medicine_id: int, user_id: int) -> bool:
    """Safely deactivate or reactivate a medicine without deleting historical batch/transaction records."""
    med = fetch_one("SELECT MedicineName, IsActive FROM dbo.Medicines WHERE MedicineID = ?", (medicine_id,))
    if not med:
        raise ValueError("Medicine not found.")
    new_state = 0 if med["IsActive"] else 1
    with db_cursor() as cur:
        cur.execute("UPDATE dbo.Medicines SET IsActive = ? WHERE MedicineID = ?", (new_state, medicine_id))
        cur.execute(
            "INSERT INTO dbo.AuditLogs (UserID, Action, EntityType, EntityID, Details) VALUES (?, ?, ?, ?, ?)",
            (user_id, "Medicine Reactivated" if new_state else "Medicine Deactivated",
             "Medicine", medicine_id, f"Medicine '{med['MedicineName']}' IsActive={new_state}"),
        )
    return bool(new_state)


def _to_decimal(val, field: str) -> Decimal:
    if val is None or str(val).strip() == "":
        return Decimal("0.00")
    try:
        dec = Decimal(str(val).strip())
    except InvalidOperation as exc:
        raise ValueError(f"{field} must be a valid number.") from exc
    if dec < 0:
        raise ValueError(f"{field} cannot be negative.")
    return dec


def create_batch(medicine_id: int, data: dict, user_id: int) -> int:
    """Create a new batch + initial inventory + optional Stock Received transaction atomically."""
    batch_num = (data.get("batch_number") or "").strip().upper()
    if not batch_num:
        raise ValueError("Batch number is required.")

    raw_exp = (data.get("expiry_date") or "").strip()
    exp_parsed = parse_packaging_date(raw_exp, role="expiry")
    if not exp_parsed.normalized_date:
        raise ValueError(f"Valid expiry date is required: {exp_parsed.note}")
    exp_iso = exp_parsed.normalized_date
    orig_exp = (data.get("original_expiry_text") or "").strip() or raw_exp

    raw_mfg = (data.get("manufacturing_date") or "").strip()
    mfg_iso = None
    if raw_mfg:
        mfg_parsed = parse_packaging_date(raw_mfg, role="mfg")
        if not mfg_parsed.normalized_date:
            raise ValueError(f"Invalid manufacturing date: {mfg_parsed.note}")
        mfg_iso = mfg_parsed.normalized_date

    ok_order, msg = validate_date_order(mfg_iso, exp_iso)
    if not ok_order:
        raise ValueError(msg)

    try:
        qty = int(str(data.get("quantity_received", "0")).strip())
        reorder = int(str(data.get("reorder_level", "20")).strip())
    except ValueError as exc:
        raise ValueError("Quantity and reorder level must be whole numbers.") from exc
    if qty < 0 or reorder < 0:
        raise ValueError("Quantity and reorder level cannot be negative.")

    purchase_price = _to_decimal(data.get("purchase_price", "0"), "Purchase price")
    selling_price = _to_decimal(data.get("selling_price", "0"), "Selling price")
    supplier_id = int(data["supplier_id"]) if (data.get("supplier_id") or "").strip().isdigit() else None
    batch_status = "Expired" if date.fromisoformat(exp_iso) < date.today() else ("Active" if qty > 0 else "Depleted")

    with db_cursor() as cur:
        cur.execute(
            "SELECT BatchID FROM dbo.Batches WHERE MedicineID = ? AND LOWER(BatchNumber) = LOWER(?)",
            (medicine_id, batch_num),
        )
        if cur.fetchone():
            raise ValueError(f"Batch '{batch_num}' already exists for this medicine.")

        cur.execute(
            """
            INSERT INTO dbo.Batches
                (MedicineID, BatchNumber, ManufacturingDate, ExpiryDate, OriginalExpiryText,
                 SupplierID, PurchasePrice, SellingPrice, BatchStatus)
            OUTPUT INSERTED.BatchID
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (medicine_id, batch_num, mfg_iso, exp_iso, orig_exp, supplier_id, purchase_price, selling_price, batch_status),
        )
        batch_id = cur.fetchone()[0]

        cur.execute(
            "INSERT INTO dbo.Inventory (BatchID, QuantityReceived, AvailableQuantity, ReorderLevel) VALUES (?, ?, ?, ?)",
            (batch_id, qty, qty, reorder),
        )
        if qty > 0:
            cur.execute(
                "INSERT INTO dbo.StockTransactions (BatchID, UserID, TransactionType, Quantity, Reference, Remarks) "
                "VALUES (?, ?, 'Stock Received', ?, ?, ?)",
                (batch_id, user_id, qty, (data.get("reference") or f"BATCH-{batch_num}").strip(),
                 (data.get("remarks") or "Initial batch stock").strip()),
            )
        cur.execute(
            "INSERT INTO dbo.AuditLogs (UserID, Action, EntityType, EntityID, Details) VALUES (?, ?, ?, ?, ?)",
            (user_id, "Batch Created", "Batch", batch_id, f"Batch {batch_num} (EXP {exp_iso}, Qty {qty})"),
        )
    return batch_id


def update_batch(batch_id: int, data: dict, user_id: int) -> None:
    """Update editable metadata for an existing batch (dates, supplier, prices, reorder level)."""
    raw_exp = (data.get("expiry_date") or "").strip()
    exp_parsed = parse_packaging_date(raw_exp, role="expiry")
    if not exp_parsed.normalized_date:
        raise ValueError(f"Invalid expiry date: {exp_parsed.note}")
    exp_iso = exp_parsed.normalized_date

    raw_mfg = (data.get("manufacturing_date") or "").strip()
    mfg_iso = None
    if raw_mfg:
        mfg_parsed = parse_packaging_date(raw_mfg, role="mfg")
        if not mfg_parsed.normalized_date:
            raise ValueError(f"Invalid manufacturing date: {mfg_parsed.note}")
        mfg_iso = mfg_parsed.normalized_date

    ok_order, msg = validate_date_order(mfg_iso, exp_iso)
    if not ok_order:
        raise ValueError(msg)

    purchase_price = _to_decimal(data.get("purchase_price", "0"), "Purchase price")
    selling_price = _to_decimal(data.get("selling_price", "0"), "Selling price")
    supplier_id = int(data["supplier_id"]) if (data.get("supplier_id") or "").strip().isdigit() else None
    try:
        reorder = int(str(data.get("reorder_level", "20")).strip())
    except ValueError as exc:
        raise ValueError("Reorder level must be a whole number.") from exc
    if reorder < 0:
        raise ValueError("Reorder level cannot be negative.")

    with db_cursor() as cur:
        cur.execute(
            """
            UPDATE dbo.Batches
            SET ManufacturingDate=?, ExpiryDate=?, SupplierID=?, PurchasePrice=?, SellingPrice=?
            WHERE BatchID=?
            """,
            (mfg_iso, exp_iso, supplier_id, purchase_price, selling_price, batch_id),
        )
        cur.execute("UPDATE dbo.Inventory SET ReorderLevel = ? WHERE BatchID = ?", (reorder, batch_id))
        cur.execute(
            "INSERT INTO dbo.AuditLogs (UserID, Action, EntityType, EntityID, Details) VALUES (?, ?, ?, ?, ?)",
            (user_id, "Batch Updated", "Batch", batch_id, f"Updated batch metadata (EXP {exp_iso})"),
        )
