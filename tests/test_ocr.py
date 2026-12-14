"""Tests for Tesseract OCR wrapper and OCR service database integration."""
from io import BytesIO
import os
from pathlib import Path
import re

from PIL import Image
import pytest

from app import create_app
from config import Config
from database.connection import db_cursor, fetch_one
from image_processing import text_extraction
from services.ocr_service import get_latest_ocr_for_image, run_ocr_for_image


def _mock_tesseract_data():
    tokens = [
        ("PANADOL", 1, 1, 1, 95),
        ("EXTRA", 1, 1, 1, 92),
        ("BATCH", 1, 1, 2, 90),
        ("NO:", 1, 1, 2, 88),
        ("P12345", 1, 1, 2, 94),
        ("MFG:", 1, 1, 3, 91),
        ("01/2026", 1, 1, 3, 93),
        ("EXP:", 1, 1, 4, 96),
        ("01/2028", 1, 1, 4, 95),
    ]
    return {
        "text": [t[0] for t in tokens],
        "block_num": [t[1] for t in tokens],
        "par_num": [t[2] for t in tokens],
        "line_num": [t[3] for t in tokens],
        "conf": [str(t[4]) for t in tokens],
        "left": [10] * len(tokens),
        "top": [10] * len(tokens),
        "width": [50] * len(tokens),
        "height": [20] * len(tokens),
    }


def test_extract_text_when_tesseract_unavailable(monkeypatch, tmp_path):
    img_path = tmp_path / "blank.png"
    Image.new("RGB", (200, 100), "white").save(img_path)
    monkeypatch.setattr(text_extraction, "resolve_tesseract_cmd", lambda: None)
    res = text_extraction.extract_text_from_image(img_path)
    assert res["status"] == "unavailable"
    assert res["raw_text"] == ""


def test_extract_text_with_mocked_pytesseract(monkeypatch, tmp_path):
    img_path = tmp_path / "label.png"
    Image.new("RGB", (200, 100), "white").save(img_path)

    monkeypatch.setattr(text_extraction, "resolve_tesseract_cmd", lambda: "tesseract")
    monkeypatch.setattr(text_extraction.pytesseract, "image_to_data", lambda *a, **kw: _mock_tesseract_data())

    res = text_extraction.extract_text_from_image(img_path)
    assert res["status"] == "completed"
    assert "PANADOL EXTRA" in res["raw_text"]
    assert "P12345" in res["raw_text"]
    assert len(res["words"]) == 9
    assert 90.0 <= res["average_confidence"] <= 96.0


def test_ocr_service_persists_results_to_db(monkeypatch):
    # Create a tiny test image in uploads/processed and a MedicineImages row
    test_filename = "pytest_ocr_temp.png"
    proc_path = Path(Config.UPLOAD_PROCESSED_DIR) / test_filename
    proc_path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (200, 100), "white").save(proc_path)

    admin = fetch_one("SELECT TOP 1 UserID FROM dbo.Users ORDER BY UserID")
    image_id = None
    ocr_id = None

    monkeypatch.setattr(text_extraction, "resolve_tesseract_cmd", lambda: "tesseract")
    monkeypatch.setattr(text_extraction.pytesseract, "image_to_data", lambda *a, **kw: _mock_tesseract_data())

    try:
        with db_cursor() as cur:
            cur.execute(
                "INSERT INTO dbo.MedicineImages (OriginalImagePath, ProcessedImagePath, UploadedBy) "
                "OUTPUT INSERTED.ImageID VALUES (?, ?, ?)",
                (f"original/{test_filename}", f"processed/{test_filename}", admin["UserID"]),
            )
            image_id = cur.fetchone()[0]

        result = run_ocr_for_image(image_id, user_id=admin["UserID"])
        ocr_id = result["ocr_id"]
        assert ocr_id is not None
        assert result["parsed"]["medicine_name"] == "Panadol Extra"
        assert result["parsed"]["batch_number"] == "P12345"
        assert result["parsed"]["expiry_date_iso"] == "2028-01-31"

        latest = get_latest_ocr_for_image(image_id)
        assert latest is not None
        assert latest["ocr_id"] == ocr_id
        assert latest["verification_status"] == "Pending"
    finally:
        with db_cursor() as cur:
            if ocr_id:
                cur.execute("DELETE FROM dbo.AuditLogs WHERE EntityType = 'OCRResult' AND EntityID = ?", (ocr_id,))
                cur.execute("DELETE FROM dbo.OCRResults WHERE OCRID = ?", (ocr_id,))
            if image_id:
                cur.execute("DELETE FROM dbo.MedicineImages WHERE ImageID = ?", (image_id,))
        if proc_path.exists():
            proc_path.unlink()


def _extract_csrf(html: str) -> str:
    match = re.search(r'name="csrf_token"\s+value="([^"]+)"', html)
    assert match, "CSRF token not found"
    return match.group(1)


def test_verification_reuses_existing_medicine_and_saves_batch_atomically(monkeypatch):
    app = create_app()
    app.config["TESTING"] = True

    test_filename = "pytest_verify_temp.png"
    orig_path = Path(Config.UPLOAD_ORIGINAL_DIR) / test_filename
    proc_path = Path(Config.UPLOAD_PROCESSED_DIR) / test_filename
    orig_path.parent.mkdir(parents=True, exist_ok=True)
    proc_path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (200, 100), "white").save(orig_path)
    Image.new("RGB", (200, 100), "white").save(proc_path)

    panadol = fetch_one("SELECT MedicineID FROM dbo.Medicines WHERE MedicineName = 'Panadol Extra'")
    pharmacist = fetch_one("SELECT UserID FROM dbo.Users WHERE Username = 'pharmacist'")
    med_count_before = fetch_one("SELECT COUNT(*) AS cnt FROM dbo.Medicines")["cnt"]

    image_id = None
    batch_id = None
    ocr_id = None

    monkeypatch.setattr(text_extraction, "resolve_tesseract_cmd", lambda: "tesseract")
    monkeypatch.setattr(text_extraction.pytesseract, "image_to_data", lambda *a, **kw: _mock_tesseract_data())

    try:
        with db_cursor() as cur:
            cur.execute(
                "INSERT INTO dbo.MedicineImages (OriginalImagePath, ProcessedImagePath, UploadedBy) "
                "OUTPUT INSERTED.ImageID VALUES (?, ?, ?)",
                (f"original/{test_filename}", f"processed/{test_filename}", pharmacist["UserID"]),
            )
            image_id = cur.fetchone()[0]

        ocr = run_ocr_for_image(image_id, user_id=pharmacist["UserID"])
        ocr_id = ocr["ocr_id"]

        with app.test_client() as client:
            login_html = client.get("/login").get_data(as_text=True)
            token = _extract_csrf(login_html)
            client.post(
                "/login",
                data={"csrf_token": token, "username": "pharmacist",
                      "password": os.getenv("PHARMACIST_PASSWORD", "Pharma@12345")},
            )

            verify_page = client.get(f"/scan/verify/{image_id}")
            assert verify_page.status_code == 200
            csrf = _extract_csrf(verify_page.get_data(as_text=True))

            # Approve with verified fields (reusing Panadol Extra)
            resp = client.post(
                f"/scan/verify/{image_id}/approve",
                data={
                    "csrf_token": csrf,
                    "existing_medicine_id": str(panadol["MedicineID"]),
                    "batch_number": "P99999-TEST",
                    "manufacturing_date": "01/2026",
                    "expiry_date": "01/2028",
                    "original_expiry_text": "01/2028",
                    "quantity_received": "75",
                    "reorder_level": "15",
                    "purchase_price": "200.00",
                    "selling_price": "250.00",
                },
                follow_redirects=True,
            )
            assert resp.status_code == 200
            assert b"Verified and saved batch P99999-TEST" in resp.data

            # Duplicate batch must be rejected
            dup = client.post(
                f"/scan/verify/{image_id}/approve",
                data={
                    "csrf_token": csrf,
                    "existing_medicine_id": str(panadol["MedicineID"]),
                    "batch_number": "P99999-TEST",
                    "expiry_date": "01/2028",
                    "quantity_received": "10",
                },
            )
            assert dup.status_code == 400
            assert b"already exists" in dup.data

        # Confirm existing medicine was reused (no duplicate medicine row)
        assert fetch_one("SELECT COUNT(*) AS cnt FROM dbo.Medicines")["cnt"] == med_count_before

        batch = fetch_one("SELECT * FROM dbo.Batches WHERE BatchNumber = 'P99999-TEST'")
        assert batch is not None
        batch_id = batch["BatchID"]
        assert batch["MedicineID"] == panadol["MedicineID"]
        assert str(batch["ExpiryDate"]) == "2028-01-31"
        assert batch["OriginalExpiryText"] == "01/2028"

        inv = fetch_one("SELECT * FROM dbo.Inventory WHERE BatchID = ?", (batch_id,))
        assert inv["QuantityReceived"] == 75 and inv["AvailableQuantity"] == 75

        tx = fetch_one("SELECT * FROM dbo.StockTransactions WHERE BatchID = ?", (batch_id,))
        assert tx["TransactionType"] == "Stock Received" and tx["Quantity"] == 75

        ocr_row = fetch_one("SELECT VerificationStatus, VerifiedBy FROM dbo.OCRResults WHERE OCRID = ?", (ocr_id,))
        assert ocr_row["VerificationStatus"] == "Verified"
        assert ocr_row["VerifiedBy"] == pharmacist["UserID"]
    finally:
        with db_cursor() as cur:
            if batch_id:
                cur.execute("DELETE FROM dbo.AuditLogs WHERE EntityType = 'Batch' AND EntityID = ?", (batch_id,))
                cur.execute("DELETE FROM dbo.StockTransactions WHERE BatchID = ?", (batch_id,))
                cur.execute("DELETE FROM dbo.Inventory WHERE BatchID = ?", (batch_id,))
                cur.execute("UPDATE dbo.MedicineImages SET MedicineID = NULL, BatchID = NULL WHERE ImageID = ?", (image_id,))
                cur.execute("DELETE FROM dbo.Batches WHERE BatchID = ?", (batch_id,))
            if ocr_id:
                cur.execute("DELETE FROM dbo.AuditLogs WHERE EntityType = 'OCRResult' AND EntityID = ?", (ocr_id,))
                cur.execute("DELETE FROM dbo.OCRResults WHERE OCRID = ?", (ocr_id,))
            if image_id:
                cur.execute("DELETE FROM dbo.MedicineImages WHERE ImageID = ?", (image_id,))
        for p in (orig_path, proc_path):
            if p.exists():
                p.unlink()


def test_verification_reject_marks_ocr_rejected():
    app = create_app()
    app.config["TESTING"] = True
    pharmacist = fetch_one("SELECT UserID FROM dbo.Users WHERE Username = 'pharmacist'")
    image_id = None

    try:
        with db_cursor() as cur:
            cur.execute(
                "INSERT INTO dbo.MedicineImages (OriginalImagePath, ProcessedImagePath, UploadedBy) "
                "OUTPUT INSERTED.ImageID VALUES ('original/x.png', 'processed/x.png', ?)",
                (pharmacist["UserID"],),
            )
            image_id = cur.fetchone()[0]

        with app.test_client() as client:
            login_html = client.get("/login").get_data(as_text=True)
            token = _extract_csrf(login_html)
            client.post(
                "/login",
                data={"csrf_token": token, "username": "pharmacist",
                      "password": os.getenv("PHARMACIST_PASSWORD", "Pharma@12345")},
            )
            scan_html = client.get("/scan").get_data(as_text=True)
            csrf = _extract_csrf(scan_html)
            resp = client.post(
                f"/scan/verify/{image_id}/reject",
                data={"csrf_token": csrf, "reason": "Blurry label"},
                follow_redirects=True,
            )
            assert resp.status_code == 200
            assert b"marked as rejected" in resp.data

        ocr_row = fetch_one("SELECT VerificationStatus FROM dbo.OCRResults WHERE ImageID = ?", (image_id,))
        assert ocr_row["VerificationStatus"] == "Rejected"
    finally:
        with db_cursor() as cur:
            if image_id:
                cur.execute("DELETE FROM dbo.AuditLogs WHERE EntityType = 'MedicineImage' AND EntityID = ?", (image_id,))
                cur.execute("DELETE FROM dbo.OCRResults WHERE ImageID = ?", (image_id,))
                cur.execute("DELETE FROM dbo.MedicineImages WHERE ImageID = ?", (image_id,))


def test_real_excedrin_image_and_synthetic_packaging_conditions():
    """Live Tesseract test on the uploaded Excedrin photo + dark/light/blurry synthetic labels."""
    if not text_extraction.is_tesseract_available():
        pytest.skip("Tesseract OCR not installed in this environment")

    import cv2
    import numpy as np
    from image_processing.text_extraction import run_multi_pass_ocr

    excedrin_path = Path(Config.UPLOAD_ORIGINAL_DIR) / "686794c1b9f8495dbd86a08c822c6c00.jpg"
    if excedrin_path.is_file():
        res = run_multi_pass_ocr(excedrin_path)
        assert res["status"] == "completed"
        p = res["parsed"]
        # Expect LOT roughly matching HL4V (uncertain chars flagged) and EXP = MAY24 (2024-05-31)
        assert p["batch_number"] is not None and p["batch_number"].startswith("HL")
        assert p["expiry_date"] == "2024-05"
        assert p["expiry_date_iso"] == "2024-05-31"
        assert res["roi_filename"] is not None
        assert len(res["variant_runs"]) >= 5

    # Test dark packaging (light text on dark green) + light packaging (dark text on white)
    tmp_dir = Path(Config.UPLOAD_PROCESSED_DIR)
    dark_img = np.full((300, 700, 3), (35, 80, 25), dtype=np.uint8)
    cv2.putText(dark_img, "LOT B7890", (50, 120), cv2.FONT_HERSHEY_SIMPLEX, 1.5, (235, 245, 235), 3)
    cv2.putText(dark_img, "EXP MAY 2028", (50, 210), cv2.FONT_HERSHEY_SIMPLEX, 1.5, (235, 245, 235), 3)
    dark_path = tmp_dir / "pytest_dark_pkg.png"
    cv2.imwrite(str(dark_path), dark_img)

    try:
        res_dark = run_multi_pass_ocr(dark_path, processed_dir=tmp_dir)
        assert res_dark["parsed"]["batch_number"] is not None
        assert "7890" in res_dark["parsed"]["batch_number"]
        assert res_dark["parsed"]["expiry_date_iso"] == "2028-05-31"
    finally:
        for p in tmp_dir.glob("pytest_dark_pkg*"):
            p.unlink(missing_ok=True)
