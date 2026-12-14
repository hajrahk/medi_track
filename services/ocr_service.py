"""OCR orchestration and human verification service (persists verified medicine & batch records)."""
import json
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

from config import Config
from database.connection import db_cursor, fetch_all, fetch_one
from image_processing.date_validator import parse_packaging_date, validate_date_order
from image_processing.medicine_name_extractor import extract_medicine_name, suggest_catalogue_matches
from image_processing.text_extraction import (
    extract_text_from_image,
    is_tesseract_available,
    run_multi_pass_ocr,
)
from image_processing.text_parser import parse_ocr_text


def _known_medicines_full() -> list[dict]:
    return fetch_all(
        "SELECT MedicineID, MedicineName, Strength, DosageForm FROM dbo.Medicines WHERE IsActive = 1 ORDER BY MedicineName"
    )


def _known_medicine_names() -> list[str]:
    return [r["MedicineName"] for r in _known_medicines_full() if r.get("MedicineName")]


def get_med_name_debug_telemetry(image_row: dict) -> dict | None:
    """Load cached independent medicine-name OCR debug JSON for an image if present."""
    stem = Path(image_row["OriginalImagePath"]).stem
    debug_file = Path(Config.UPLOAD_PROCESSED_DIR) / f"{stem}_med_name_debug.json"
    if not debug_file.is_file():
        return None
    try:
        return json.loads(debug_file.read_text(encoding="utf-8"))
    except Exception:
        return None


def run_ocr_for_image(
    image_id: int,
    user_id: int | None = None,
    manual_crop_box: dict | None = None,
    crop_target: str = "lot_exp",
) -> dict:
    """Execute independent Medicine Name + LOT/EXP OCR pipelines and persist OCRResults.

    - When `manual_crop_box` is None: runs BOTH independent pipelines (`extract_medicine_name`
      and `run_multi_pass_ocr`).
    - When `manual_crop_box` is set and `crop_target == 'medicine_name'`: re-runs ONLY
      medicine-name OCR on that crop while preserving existing LOT/EXP values.
    - When `manual_crop_box` is set and `crop_target == 'lot_exp'`: re-runs ONLY
      LOT/EXP OCR on that crop while preserving existing medicine-name values.
    """
    img_row = fetch_one("SELECT * FROM dbo.MedicineImages WHERE ImageID = ?", (image_id,))
    if not img_row:
        raise ValueError(f"MedicineImage #{image_id} not found.")

    orig_rel = img_row["OriginalImagePath"]
    proc_rel = img_row.get("ProcessedImagePath")
    orig_path = Path(Config.UPLOAD_ORIGINAL_DIR) / Path(orig_rel).name
    known_meds = _known_medicines_full()
    known_names = [m["MedicineName"] for m in known_meds if m.get("MedicineName")]
    proc_dir = Path(Config.UPLOAD_PROCESSED_DIR)

    med_res = None
    ocr = None

    if orig_path.is_file():
        if manual_crop_box and crop_target == "medicine_name":
            med_res = extract_medicine_name(
                orig_path, processed_dir=proc_dir, known_medicines=known_meds, manual_crop_box=manual_crop_box
            )
            if med_res["status"] != "completed":
                return {
                    "ocr_id": None, "ocr_status": med_res["status"], "error": med_res["error"],
                    "raw_text": "", "average_confidence": None, "words": [],
                    "parsed": parse_ocr_text(""), "roi_filename": None, "variant_runs": [],
                }
            prev = get_latest_ocr_for_image(image_id)
            parsed = prev["parsed"] if prev else parse_ocr_text("")
            raw_text = prev["raw_text"] if prev else (med_res.get("full_product_name") or "")
            avg_conf = prev["average_confidence"] if prev else med_res.get("confidence")
            roi_lot_exp = prev.get("roi_filename") if prev else None
            best_variant = prev.get("best_variant") if prev else None
            best_psm = prev.get("best_psm") if prev else None
            cropped_regions = prev.get("cropped_regions", []) if prev else []
            variant_runs = prev.get("variant_runs", []) if prev else []
            words = []
        else:
            ocr = run_multi_pass_ocr(
                orig_path,
                processed_dir=proc_dir,
                known_medicine_names=known_names,
                manual_crop_box=manual_crop_box if crop_target == "lot_exp" else None,
            )
            if ocr["status"] != "completed":
                return {
                    "ocr_id": None, "ocr_status": ocr["status"], "error": ocr["error"],
                    "raw_text": "", "average_confidence": None, "words": [],
                    "parsed": parse_ocr_text(""), "roi_filename": None, "variant_runs": [],
                }
            parsed = ocr["parsed"]
            raw_text = ocr["raw_text"]
            avg_conf = ocr["average_confidence"]
            roi_lot_exp = ocr.get("roi_filename")
            best_variant = ocr.get("best_variant")
            best_psm = ocr.get("best_psm")
            cropped_regions = ocr.get("cropped_regions", [])
            variant_runs = ocr.get("variant_runs", [])
            words = ocr["words"]

            if not manual_crop_box:
                med_res = extract_medicine_name(orig_path, processed_dir=proc_dir, known_medicines=known_meds)
            else:
                med_res = get_med_name_debug_telemetry(img_row)

        # Merge independent Medicine Name pipeline result without overwriting LOT/EXP fields
        if med_res and med_res.get("medicine_name"):
            parsed["medicine_name"] = med_res.get("full_product_name") or med_res["medicine_name"]
            parsed["core_medicine_name"] = med_res["medicine_name"]
            parsed["product_variant"] = med_res.get("product_variant")
            if med_res.get("strength") and not parsed.get("strength"):
                parsed["strength"] = med_res["strength"]
            if med_res.get("dosage_form") and not parsed.get("dosage_form"):
                parsed["dosage_form"] = med_res["dosage_form"]
            if "medicine_name" in parsed["missing_fields"]:
                parsed["missing_fields"].remove("medicine_name")
            if med_res.get("confidence") is not None:
                parsed.setdefault("field_confidences", {})["medicine_name"] = med_res["confidence"]
                if med_res["confidence"] < 70 and "medicine_name" not in parsed["uncertain_fields"]:
                    parsed["uncertain_fields"].append("medicine_name")
        if med_res:
            parsed["catalogue_suggestions"] = med_res.get("catalogue_suggestions", [])
    else:
        # Fallback when only processed image exists (e.g., isolated unit test fixture)
        target_path = proc_dir / Path(proc_rel).name
        ocr = extract_text_from_image(target_path)
        if ocr["status"] != "completed":
            return {
                "ocr_id": None, "ocr_status": ocr["status"], "error": ocr["error"],
                "raw_text": "", "average_confidence": None, "words": [],
                "parsed": parse_ocr_text(""), "roi_filename": None, "variant_runs": [],
            }
        parsed = parse_ocr_text(ocr["raw_text"], known_medicine_names=known_names, words=ocr["words"])
        parsed["catalogue_suggestions"] = suggest_catalogue_matches(parsed.get("medicine_name"), known_meds)
        raw_text = ocr["raw_text"]
        avg_conf = ocr["average_confidence"]
        roi_lot_exp = None
        best_variant = None
        best_psm = None
        cropped_regions = []
        variant_runs = []
        words = ocr["words"]

    with db_cursor() as cur:
        cur.execute(
            """
            INSERT INTO dbo.OCRResults (
                ImageID, RawExtractedText, ExtractedMedicineName, ExtractedBatchNumber,
                ExtractedManufacturingDate, ExtractedExpiryDate, OCRConfidence, VerificationStatus
            )
            OUTPUT INSERTED.OCRID
            VALUES (?, ?, ?, ?, ?, ?, ?, 'Pending')
            """,
            (
                image_id,
                raw_text,
                parsed["medicine_name"],
                parsed["batch_number"],
                parsed["manufacturing_date_raw"] or parsed["manufacturing_date"],
                parsed["expiry_date_raw"] or parsed["expiry_date"],
                avg_conf,
            ),
        )
        ocr_id = cur.fetchone()[0]
        if user_id:
            crop_note = f" (manual {crop_target} crop)" if manual_crop_box else ""
            cur.execute(
                "INSERT INTO dbo.AuditLogs (UserID, Action, EntityType, EntityID, Details) VALUES (?, ?, ?, ?, ?)",
                (
                    user_id,
                    "OCR Extraction Run",
                    "OCRResult",
                    ocr_id,
                    f"ImageID={image_id}{crop_note}, Confidence={avg_conf}, "
                    f"MedName={parsed['medicine_name']}, Batch={parsed['batch_number']}",
                ),
            )

    return {
        "ocr_id": ocr_id,
        "ocr_status": "completed",
        "error": None,
        "raw_text": raw_text,
        "average_confidence": avg_conf,
        "words": words,
        "parsed": parsed,
        "roi_filename": roi_lot_exp,
        "med_name_result": med_res,
        "cropped_regions": cropped_regions,
        "variant_runs": variant_runs,
        "best_variant": best_variant,
        "best_psm": best_psm,
    }


def get_ocr_debug_telemetry(image_row: dict) -> dict | None:
    """Load cached multi-variant OCR debug JSON for an image if present."""
    stem = Path(image_row["OriginalImagePath"]).stem
    debug_file = Path(Config.UPLOAD_PROCESSED_DIR) / f"{stem}_ocr_debug.json"
    if not debug_file.is_file():
        return None
    try:
        return json.loads(debug_file.read_text(encoding="utf-8"))
    except Exception:
        return None


def get_latest_ocr_for_image(image_id: int) -> dict | None:
    """Fetch the most recent OCRResults row and merge both Medicine-Name and LOT/EXP telemetry."""
    row = fetch_one(
        "SELECT TOP 1 * FROM dbo.OCRResults WHERE ImageID = ? ORDER BY OCRID DESC",
        (image_id,),
    )
    if not row:
        return None
    img_row = fetch_one("SELECT * FROM dbo.MedicineImages WHERE ImageID = ?", (image_id,))
    debug = get_ocr_debug_telemetry(img_row) if img_row else None
    med_debug = get_med_name_debug_telemetry(img_row) if img_row else None
    known_meds = _known_medicines_full()
    known_names = [m["MedicineName"] for m in known_meds if m.get("MedicineName")]

    parsed = parse_ocr_text(row.get("RawExtractedText") or "", known_medicine_names=known_names)
    if row.get("ExtractedBatchNumber") and not parsed.get("batch_number"):
        parsed["batch_number"] = row["ExtractedBatchNumber"]
        if "batch_number" in parsed["missing_fields"]:
            parsed["missing_fields"].remove("batch_number")
    if med_debug and med_debug.get("medicine_name"):
        parsed["medicine_name"] = med_debug.get("full_product_name") or med_debug["medicine_name"]
        parsed["core_medicine_name"] = med_debug["medicine_name"]
        parsed["product_variant"] = med_debug.get("product_variant")
        if med_debug.get("strength") and not parsed.get("strength"):
            parsed["strength"] = med_debug["strength"]
        if "medicine_name" in parsed["missing_fields"]:
            parsed["missing_fields"].remove("medicine_name")
    elif row.get("ExtractedMedicineName") and not parsed.get("medicine_name"):
        parsed["medicine_name"] = row["ExtractedMedicineName"]
        if "medicine_name" in parsed["missing_fields"]:
            parsed["missing_fields"].remove("medicine_name")

    if debug and debug.get("field_confidences"):
        parsed["field_confidences"] = dict(debug["field_confidences"])
    if med_debug and med_debug.get("confidence") is not None:
        parsed.setdefault("field_confidences", {})["medicine_name"] = med_debug["confidence"]

    parsed["catalogue_suggestions"] = (
        med_debug.get("catalogue_suggestions")
        if med_debug and med_debug.get("catalogue_suggestions") is not None
        else suggest_catalogue_matches(parsed.get("medicine_name"), known_meds)
    )

    return {
        "ocr_id": row["OCRID"],
        "ocr_status": "completed",
        "error": None,
        "raw_text": row.get("RawExtractedText") or "",
        "average_confidence": float(row["OCRConfidence"]) if row.get("OCRConfidence") is not None else None,
        "verification_status": row["VerificationStatus"],
        "verified_by": row.get("VerifiedBy"),
        "verified_at": row.get("VerifiedAt"),
        "parsed": parsed,
        "roi_filename": debug.get("roi_filename") if debug else None,
        "med_name_result": med_debug,
        "cropped_regions": debug.get("cropped_regions", []) if debug else [],
        "variant_runs": debug.get("variant_runs", []) if debug else [],
        "best_variant": debug.get("best_variant") if debug else None,
        "best_psm": debug.get("best_psm") if debug else None,
    }


def tesseract_ready() -> bool:
    return is_tesseract_available()


def get_verification_lookups() -> dict:
    """Load dropdown lists needed on the OCR verification page."""
    return {
        "medicines": fetch_all(
            "SELECT MedicineID, MedicineName, Strength, DosageForm FROM dbo.Medicines WHERE IsActive = 1 ORDER BY MedicineName"
        ),
        "categories": fetch_all("SELECT CategoryID, CategoryName FROM dbo.Categories ORDER BY CategoryName"),
        "manufacturers": fetch_all(
            "SELECT ManufacturerID, ManufacturerName FROM dbo.Manufacturers ORDER BY ManufacturerName"
        ),
        "suppliers": fetch_all("SELECT SupplierID, SupplierName FROM dbo.Suppliers ORDER BY SupplierName"),
    }


def _parse_decimal(val, field_name: str) -> Decimal:
    if val is None or str(val).strip() == "":
        return Decimal("0.00")
    try:
        dec = Decimal(str(val).strip())
    except InvalidOperation as exc:
        raise ValueError(f"{field_name} must be a valid number.") from exc
    if dec < 0:
        raise ValueError(f"{field_name} cannot be negative.")
    return dec


def _parse_int(val, field_name: str, minimum: int = 0) -> int:
    try:
        num = int(str(val).strip())
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field_name} must be a whole number.") from exc
    if num < minimum:
        raise ValueError(f"{field_name} must be at least {minimum}.")
    return num


def approve_and_save_verification(image_id: int, user_id: int, form_data: dict) -> dict:
    """Validate human-verified OCR fields and save Medicine, Batch, Inventory, and OCR history atomically."""
    img_row = fetch_one("SELECT * FROM dbo.MedicineImages WHERE ImageID = ?", (image_id,))
    if not img_row:
        raise ValueError(f"Scan #{image_id} not found.")

    batch_number = (form_data.get("batch_number") or "").strip().upper()
    if not batch_number:
        raise ValueError("Batch number is required.")

    # Parse & validate dates (accepts YYYY-MM-DD or packaging formats like 01/2028, JAN 2028)
    raw_exp_input = (form_data.get("expiry_date") or "").strip()
    if not raw_exp_input:
        raise ValueError("Expiry date is required.")
    exp_parsed = parse_packaging_date(raw_exp_input, role="expiry")
    if not exp_parsed.normalized_date:
        raise ValueError(f"Invalid expiry date: {exp_parsed.note}")
    exp_iso = exp_parsed.normalized_date
    original_exp_text = (form_data.get("original_expiry_text") or "").strip() or raw_exp_input

    raw_mfg_input = (form_data.get("manufacturing_date") or "").strip()
    mfg_iso = None
    if raw_mfg_input:
        mfg_parsed = parse_packaging_date(raw_mfg_input, role="mfg")
        if not mfg_parsed.normalized_date:
            raise ValueError(f"Invalid manufacturing date: {mfg_parsed.note}")
        mfg_iso = mfg_parsed.normalized_date

    order_ok, order_msg = validate_date_order(mfg_iso, exp_iso)
    if not order_ok:
        raise ValueError(order_msg)

    qty_received = _parse_int(form_data.get("quantity_received", 0), "Quantity received", minimum=1)
    reorder_level = _parse_int(form_data.get("reorder_level", 20), "Reorder level", minimum=0)
    purchase_price = _parse_decimal(form_data.get("purchase_price", 0), "Purchase price")
    selling_price = _parse_decimal(form_data.get("selling_price", 0), "Selling price")
    supplier_id = int(form_data["supplier_id"]) if (form_data.get("supplier_id") or "").strip().isdigit() else None
    reference = (form_data.get("reference") or "").strip() or f"SCAN-{image_id}"
    remarks = (form_data.get("remarks") or "").strip() or f"Verified from OCR scan #{image_id}"

    existing_med_id_raw = (form_data.get("existing_medicine_id") or "").strip()
    medicine_name = (form_data.get("medicine_name") or "").strip()
    generic_name = (form_data.get("generic_name") or "").strip() or None
    strength = (form_data.get("strength") or "").strip() or None
    dosage_form = (form_data.get("dosage_form") or "").strip() or None
    pack_size = (form_data.get("pack_size") or "").strip() or None

    batch_status = "Expired" if date.fromisoformat(exp_iso) < date.today() else "Active"

    with db_cursor() as cur:
        # 1. Resolve or create Medicine record (reuse existing when appropriate)
        medicine_id = None
        if existing_med_id_raw.isdigit():
            cur.execute("SELECT MedicineID FROM dbo.Medicines WHERE MedicineID = ?", (int(existing_med_id_raw),))
            found = cur.fetchone()
            if found:
                medicine_id = found[0]

        if medicine_id is None:
            if not medicine_name:
                raise ValueError("Please select an existing medicine or enter a medicine name.")
            # Check if an existing medicine matches by name (+ strength/form when provided)
            cur.execute(
                """
                SELECT TOP 1 MedicineID FROM dbo.Medicines
                WHERE LOWER(MedicineName) = LOWER(?)
                  AND (ISNULL(LOWER(Strength), '') = ISNULL(LOWER(?), '') OR ? IS NULL)
                """,
                (medicine_name, strength, strength),
            )
            matched = cur.fetchone()
            if matched:
                medicine_id = matched[0]
            else:
                cat_raw = (form_data.get("category_id") or "").strip()
                mfg_raw = (form_data.get("manufacturer_id") or "").strip()
                if not cat_raw.isdigit() or not mfg_raw.isdigit():
                    raise ValueError("Category and Manufacturer are required when creating a new medicine.")
                cur.execute(
                    """
                    INSERT INTO dbo.Medicines
                        (MedicineName, GenericName, Strength, DosageForm, PackSize, CategoryID, ManufacturerID)
                    OUTPUT INSERTED.MedicineID
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (medicine_name, generic_name, strength, dosage_form, pack_size, int(cat_raw), int(mfg_raw)),
                )
                medicine_id = cur.fetchone()[0]

        # 2. Prevent duplicate batch for the same medicine
        cur.execute(
            "SELECT BatchID FROM dbo.Batches WHERE MedicineID = ? AND LOWER(BatchNumber) = LOWER(?)",
            (medicine_id, batch_number),
        )
        if cur.fetchone():
            raise ValueError(
                f"Batch '{batch_number}' already exists for this medicine. Duplicate batch entries are not allowed."
            )

        # 3. Create Batch record
        cur.execute(
            """
            INSERT INTO dbo.Batches
                (MedicineID, BatchNumber, ManufacturingDate, ExpiryDate, OriginalExpiryText,
                 SupplierID, PurchasePrice, SellingPrice, BatchStatus)
            OUTPUT INSERTED.BatchID
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                medicine_id, batch_number, mfg_iso, exp_iso, original_exp_text,
                supplier_id, purchase_price, selling_price, batch_status,
            ),
        )
        batch_id = cur.fetchone()[0]

        # 4. Create Inventory record and StockTransaction
        cur.execute(
            """
            INSERT INTO dbo.Inventory (BatchID, QuantityReceived, AvailableQuantity, ReorderLevel)
            VALUES (?, ?, ?, ?)
            """,
            (batch_id, qty_received, qty_received, reorder_level),
        )
        cur.execute(
            """
            INSERT INTO dbo.StockTransactions (BatchID, UserID, TransactionType, Quantity, Reference, Remarks)
            VALUES (?, ?, 'Stock Received', ?, ?, ?)
            """,
            (batch_id, user_id, qty_received, reference, remarks),
        )

        # 5. Link MedicineImages to verified MedicineID and BatchID
        cur.execute(
            "UPDATE dbo.MedicineImages SET MedicineID = ?, BatchID = ? WHERE ImageID = ?",
            (medicine_id, batch_id, image_id),
        )

        # 6. Mark latest OCRResults as Verified (or create one if manual entry without OCR)
        cur.execute("SELECT TOP 1 OCRID FROM dbo.OCRResults WHERE ImageID = ? ORDER BY OCRID DESC", (image_id,))
        ocr_row = cur.fetchone()
        if ocr_row:
            ocr_id = ocr_row[0]
            cur.execute(
                """
                UPDATE dbo.OCRResults
                SET VerificationStatus = 'Verified', VerifiedBy = ?, VerifiedAt = SYSDATETIME()
                WHERE OCRID = ?
                """,
                (user_id, ocr_id),
            )
        else:
            cur.execute(
                """
                INSERT INTO dbo.OCRResults
                    (ImageID, RawExtractedText, ExtractedMedicineName, ExtractedBatchNumber,
                     ExtractedManufacturingDate, ExtractedExpiryDate, VerificationStatus, VerifiedBy, VerifiedAt)
                OUTPUT INSERTED.OCRID
                VALUES (?, '', ?, ?, ?, ?, 'Verified', ?, SYSDATETIME())
                """,
                (image_id, medicine_name or None, batch_number, raw_mfg_input or None, original_exp_text, user_id),
            )
            ocr_id = cur.fetchone()[0]

        # 7. Record AuditLog
        cur.execute(
            "INSERT INTO dbo.AuditLogs (UserID, Action, EntityType, EntityID, Details) VALUES (?, ?, ?, ?, ?)",
            (
                user_id,
                "OCR Verified & Batch Saved",
                "Batch",
                batch_id,
                f"ImageID={image_id}, MedicineID={medicine_id}, Batch={batch_number}, EXP={exp_iso}, Qty={qty_received}",
            ),
        )

    return {
        "medicine_id": medicine_id,
        "batch_id": batch_id,
        "batch_number": batch_number,
        "expiry_date": exp_iso,
        "batch_status": batch_status,
        "ocr_id": ocr_id,
    }


def reject_ocr_scan(image_id: int, user_id: int, reason: str = "") -> None:
    """Mark the scan's OCR result as Rejected so staff can rescan."""
    img_row = fetch_one("SELECT ImageID FROM dbo.MedicineImages WHERE ImageID = ?", (image_id,))
    if not img_row:
        raise ValueError(f"Scan #{image_id} not found.")

    with db_cursor() as cur:
        cur.execute("SELECT TOP 1 OCRID FROM dbo.OCRResults WHERE ImageID = ? ORDER BY OCRID DESC", (image_id,))
        ocr_row = cur.fetchone()
        if ocr_row:
            cur.execute(
                """
                UPDATE dbo.OCRResults
                SET VerificationStatus = 'Rejected', VerifiedBy = ?, VerifiedAt = SYSDATETIME()
                WHERE OCRID = ?
                """,
                (user_id, ocr_row[0]),
            )
        else:
            cur.execute(
                """
                INSERT INTO dbo.OCRResults
                    (ImageID, RawExtractedText, VerificationStatus, VerifiedBy, VerifiedAt)
                VALUES (?, '', 'Rejected', ?, SYSDATETIME())
                """,
                (image_id, user_id),
            )
        cur.execute(
            "INSERT INTO dbo.AuditLogs (UserID, Action, EntityType, EntityID, Details) VALUES (?, ?, ?, ?, ?)",
            (user_id, "OCR Rejected", "MedicineImage", image_id, reason or "Rejected for rescan"),
        )
