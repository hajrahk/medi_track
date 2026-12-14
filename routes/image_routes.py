"""Image upload, OpenCV preprocessing preview, OCR extraction, and authenticated media routes."""
from pathlib import Path

from flask import (
    Blueprint,
    abort,
    flash,
    redirect,
    render_template,
    request,
    send_from_directory,
    session,
    url_for,
)

from config import Config
from database.connection import db_cursor, fetch_all, fetch_one
from image_processing.image_loader import validate_and_save_upload
from image_processing.preprocessing import PROFILES, run_preprocessing_pipeline
from services.auth_service import login_required
from services.ocr_service import (
    approve_and_save_verification,
    get_latest_ocr_for_image,
    get_med_name_debug_telemetry,
    get_ocr_debug_telemetry,
    get_verification_lookups,
    reject_ocr_scan,
    run_ocr_for_image,
    tesseract_ready,
)

bp = Blueprint("image", __name__)


def _recent_scans(limit: int = 10):
    return fetch_all(
        """
        SELECT TOP (?)
            mi.ImageID,
            mi.OriginalImagePath,
            mi.ProcessedImagePath,
            mi.UploadedAt,
            u.FullName AS UploadedByName,
            (SELECT TOP 1 VerificationStatus FROM dbo.OCRResults o
             WHERE o.ImageID = mi.ImageID ORDER BY o.OCRID DESC) AS OCRStatus
        FROM dbo.MedicineImages mi
        INNER JOIN dbo.Users u ON u.UserID = mi.UploadedBy
        ORDER BY mi.UploadedAt DESC, mi.ImageID DESC
        """,
        (limit,),
    )


def _preview_context_for_image(image_row: dict, pipeline_result: dict | None = None) -> dict:
    orig_name = Path(image_row["OriginalImagePath"]).name
    stem = Path(orig_name).stem
    proc_dir = Path(Config.UPLOAD_PROCESSED_DIR)
    gray_name = f"{stem}_gray.png"
    enhanced_name = f"{stem}_enhanced.png"
    threshold_name = f"{stem}_threshold.png"
    inverted_name = f"{stem}_inverted.png"
    processed_name = (
        Path(image_row["ProcessedImagePath"]).name
        if image_row.get("ProcessedImagePath")
        else f"{stem}_processed.png"
    )
    segmented_name = f"{stem}_segmented.png"
    roi_lot_exp_name = f"{stem}_roi_lot_exp.png"
    roi_med_name = f"{stem}_roi_med_name.png"
    prominent_name = f"{stem}_prominent_regions.png"
    sharpened_name = f"{stem}_sharpened.png"

    return {
        "image_id": image_row["ImageID"],
        "original_filename": orig_name,
        "gray_filename": gray_name if (proc_dir / gray_name).is_file() else None,
        "enhanced_filename": enhanced_name if (proc_dir / enhanced_name).is_file() else None,
        "sharpened_filename": sharpened_name if (proc_dir / sharpened_name).is_file() else None,
        "threshold_filename": threshold_name if (proc_dir / threshold_name).is_file() else None,
        "inverted_filename": inverted_name if (proc_dir / inverted_name).is_file() else None,
        "processed_filename": processed_name if (proc_dir / processed_name).is_file() else None,
        "segmented_filename": segmented_name if (proc_dir / segmented_name).is_file() else None,
        "prominent_overlay_filename": prominent_name if (proc_dir / prominent_name).is_file() else None,
        "roi_lot_exp_filename": roi_lot_exp_name if (proc_dir / roi_lot_exp_name).is_file() else None,
        "roi_med_name_filename": roi_med_name if (proc_dir / roi_med_name).is_file() else None,
        "uploaded_at": image_row.get("UploadedAt"),
        "pipeline": pipeline_result,
    }


@bp.route("/scan", methods=["GET"])
@login_required
def scan_page():
    selected_id = request.args.get("image_id", type=int)
    preview = None
    ocr_result = None
    if selected_id:
        row = fetch_one("SELECT * FROM dbo.MedicineImages WHERE ImageID = ?", (selected_id,))
        if row:
            preview = _preview_context_for_image(row)
            ocr_result = get_latest_ocr_for_image(selected_id)
    return render_template(
        "scan_medicine.html",
        profiles=PROFILES,
        preview=preview,
        ocr_result=ocr_result,
        ocr_ready=tesseract_ready(),
        recent_scans=_recent_scans(),
    )


@bp.route("/scan/process", methods=["POST"])
@login_required
def process_scan():
    profile = request.form.get("profile", "auto")
    if profile not in PROFILES and profile != "custom":
        profile = "auto"

    custom_options = None
    if profile == "custom":
        custom_options = {
            "denoise": request.form.get("denoise", "gaussian"),
            "contrast": request.form.get("contrast", "clahe"),
            "threshold": request.form.get("threshold", "otsu"),
            "morphology": request.form.get("morphology", "none"),
        }

    reprocess_id = request.form.get("reprocess_image_id", type=int)

    try:
        if reprocess_id:
            row = fetch_one("SELECT * FROM dbo.MedicineImages WHERE ImageID = ?", (reprocess_id,))
            if not row:
                flash("Scan record not found.", "danger")
                return redirect(url_for("image.scan_page"))
            orig_filename = Path(row["OriginalImagePath"]).name
            orig_path = Path(Config.UPLOAD_ORIGINAL_DIR) / orig_filename
            result = run_preprocessing_pipeline(orig_path, profile=profile, custom_options=custom_options)
            rel_processed = f"processed/{result['processed_filename']}"
            with db_cursor() as cur:
                cur.execute(
                    "UPDATE dbo.MedicineImages SET ProcessedImagePath = ? WHERE ImageID = ?",
                    (rel_processed, reprocess_id),
                )
            image_id = reprocess_id
            flash("Image re-processed with updated settings.", "success")
        else:
            file_storage = request.files.get("medicine_image")
            orig_path, orig_filename = validate_and_save_upload(file_storage)
            result = run_preprocessing_pipeline(orig_path, profile=profile, custom_options=custom_options)

            rel_original = f"original/{orig_filename}"
            rel_processed = f"processed/{result['processed_filename']}"

            with db_cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO dbo.MedicineImages (OriginalImagePath, ProcessedImagePath, UploadedBy)
                    OUTPUT INSERTED.ImageID
                    VALUES (?, ?, ?)
                    """,
                    (rel_original, rel_processed, session["user_id"]),
                )
                image_id = cur.fetchone()[0]
                cur.execute(
                    "INSERT INTO dbo.AuditLogs (UserID, Action, EntityType, EntityID, Details) VALUES (?, ?, ?, ?, ?)",
                    (
                        session["user_id"],
                        "Image Uploaded & Preprocessed",
                        "MedicineImage",
                        image_id,
                        f"Profile: {profile}, Regions: {result['region_count']}",
                    ),
                )
            flash("Image uploaded and preprocessed successfully.", "success")

        image_row = fetch_one("SELECT * FROM dbo.MedicineImages WHERE ImageID = ?", (image_id,))
        ocr_result = run_ocr_for_image(image_id, user_id=session["user_id"])
        preview = _preview_context_for_image(image_row, pipeline_result=result)
        return render_template(
            "scan_medicine.html",
            profiles=PROFILES,
            preview=preview,
            ocr_result=ocr_result,
            ocr_ready=tesseract_ready(),
            recent_scans=_recent_scans(),
        )
    except ValueError as exc:
        flash(str(exc), "danger")
        return redirect(url_for("image.scan_page"))
    except Exception as exc:
        flash(f"Image processing failed: {exc}", "danger")
        return redirect(url_for("image.scan_page"))


@bp.route("/scan/ocr/<int:image_id>", methods=["POST"])
@login_required
def run_ocr_route(image_id):
    """Run or re-run multi-variant OCR extraction (full automatic ROI or manual user crop)."""
    row = fetch_one("SELECT * FROM dbo.MedicineImages WHERE ImageID = ?", (image_id,))
    if not row:
        flash("Scan record not found.", "danger")
        return redirect(url_for("image.scan_page"))

    manual_crop_box = None
    cx = request.form.get("crop_x", "").strip()
    cy = request.form.get("crop_y", "").strip()
    cw = request.form.get("crop_w", "").strip()
    ch = request.form.get("crop_h", "").strip()
    if all([cx, cy, cw, ch]):
        try:
            manual_crop_box = {"x": float(cx), "y": float(cy), "w": float(cw), "h": float(ch)}
        except ValueError:
            manual_crop_box = None

    crop_target = request.form.get("crop_target", "lot_exp").strip()
    if crop_target not in ("lot_exp", "medicine_name"):
        crop_target = "lot_exp"

    ocr_result = run_ocr_for_image(
        image_id,
        user_id=session["user_id"],
        manual_crop_box=manual_crop_box,
        crop_target=crop_target,
    )
    if ocr_result["ocr_status"] == "completed":
        if manual_crop_box:
            label = "medicine-name" if crop_target == "medicine_name" else "LOT/EXP"
            msg = f"OCR extraction completed on selected {label} crop."
        else:
            msg = "Multi-pass Medicine Name & LOT/EXP OCR extraction completed."
        flash(f"{msg} Please verify all extracted fields.", "success")
    else:
        flash(ocr_result.get("error") or "OCR could not run.", "warning")

    if request.form.get("redirect_to") == "verify":
        return redirect(url_for("image.verify_scan_page", image_id=image_id))

    preview = _preview_context_for_image(row)
    return render_template(
        "scan_medicine.html",
        profiles=PROFILES,
        preview=preview,
        ocr_result=ocr_result,
        ocr_ready=tesseract_ready(),
        recent_scans=_recent_scans(),
    )


@bp.route("/scan/debug/<int:image_id>", methods=["GET"])
@login_required
def ocr_debug_page(image_id):
    """OCR Debugging & Evaluation Mode showing Medicine-Name & LOT/EXP stages and candidate decisions."""
    image_row = fetch_one("SELECT * FROM dbo.MedicineImages WHERE ImageID = ?", (image_id,))
    if not image_row:
        flash("Scan record not found.", "danger")
        return redirect(url_for("image.scan_page"))

    preview = _preview_context_for_image(image_row)
    ocr_result = get_latest_ocr_for_image(image_id)
    debug_data = get_ocr_debug_telemetry(image_row) or {}
    med_debug = get_med_name_debug_telemetry(image_row) or {}
    return render_template(
        "ocr_debug.html",
        image_row=image_row,
        preview=preview,
        ocr_result=ocr_result,
        debug_data=debug_data,
        med_debug=med_debug,
    )


@bp.route("/scan/verify/<int:image_id>", methods=["GET"])
@login_required
def verify_scan_page(image_id):
    """Display original + processed images and editable verification form."""
    image_row = fetch_one("SELECT * FROM dbo.MedicineImages WHERE ImageID = ?", (image_id,))
    if not image_row:
        flash("Scan record not found.", "danger")
        return redirect(url_for("image.scan_page"))

    ocr_result = get_latest_ocr_for_image(image_id)
    lookups = get_verification_lookups()
    matched_medicine_id = image_row.get("MedicineID")
    if not matched_medicine_id and ocr_result and ocr_result.get("parsed", {}).get("medicine_name"):
        extracted = ocr_result["parsed"]["medicine_name"].lower()
        for m in lookups["medicines"]:
            if m["MedicineName"].lower() == extracted:
                matched_medicine_id = m["MedicineID"]
                break

    return render_template(
        "verify_medicine.html",
        image_row=image_row,
        preview=_preview_context_for_image(image_row),
        ocr_result=ocr_result,
        ocr_ready=tesseract_ready(),
        lookups=lookups,
        matched_medicine_id=matched_medicine_id,
        already_verified=bool(image_row.get("BatchID")),
        form_values={},
    )


@bp.route("/scan/verify/<int:image_id>/approve", methods=["POST"])
@login_required
def approve_verification(image_id):
    """Validate and save human-verified OCR fields into Medicines, Batches, Inventory, and OCRResults."""
    image_row = fetch_one("SELECT * FROM dbo.MedicineImages WHERE ImageID = ?", (image_id,))
    if not image_row:
        flash("Scan record not found.", "danger")
        return redirect(url_for("image.scan_page"))

    try:
        saved = approve_and_save_verification(image_id, session["user_id"], request.form)
        flash(
            f"Verified and saved batch {saved['batch_number']} (EXP {saved['expiry_date']}) to inventory.",
            "success",
        )
        return redirect(url_for("image.scan_page", image_id=image_id))
    except ValueError as exc:
        flash(str(exc), "danger")
        return render_template(
            "verify_medicine.html",
            image_row=image_row,
            preview=_preview_context_for_image(image_row),
            ocr_result=get_latest_ocr_for_image(image_id),
            ocr_ready=tesseract_ready(),
            lookups=get_verification_lookups(),
            matched_medicine_id=int(request.form["existing_medicine_id"])
            if (request.form.get("existing_medicine_id") or "").isdigit()
            else None,
            already_verified=bool(image_row.get("BatchID")),
            form_values=request.form,
        ), 400


@bp.route("/scan/verify/<int:image_id>/reject", methods=["POST"])
@login_required
def reject_verification(image_id):
    """Reject OCR scan so staff can upload/rescan a clearer image."""
    try:
        reject_ocr_scan(image_id, session["user_id"], request.form.get("reason", "").strip())
        flash("Scan marked as rejected. Please upload or capture a clearer image.", "warning")
    except ValueError as exc:
        flash(str(exc), "danger")
    return redirect(url_for("image.scan_page"))


@bp.route("/uploads/<folder>/<filename>")
@login_required
def serve_upload(folder, filename):
    """Serve original or processed images only to authenticated users."""
    if folder == "original":
        directory = Path(Config.UPLOAD_ORIGINAL_DIR)
    elif folder == "processed":
        directory = Path(Config.UPLOAD_PROCESSED_DIR)
    else:
        abort(404)

    safe_name = Path(filename).name
    if safe_name != filename or not (directory / safe_name).is_file():
        abort(404)
    return send_from_directory(directory, safe_name)
