"""Unit and integration tests for Milestone 3: Image Upload & OpenCV Preprocessing."""
from io import BytesIO
import os
from pathlib import Path
import re

import cv2
import numpy as np
from PIL import Image, ImageDraw
import pytest
from werkzeug.datastructures import FileStorage

from app import create_app
from config import Config
from database.connection import db_cursor, fetch_one
from image_processing.enhancement import apply_morphology, apply_threshold, enhance_contrast
from image_processing.image_loader import allowed_extension, validate_and_save_upload
from image_processing.preprocessing import (
    remove_noise,
    resize_image,
    run_preprocessing_pipeline,
    to_grayscale,
)
from image_processing.segmentation import detect_text_regions


def _make_sample_medicine_label_bytes(width=600, height=320) -> bytes:
    """Create a synthetic medicine packaging label PNG in memory for testing."""
    img = Image.new("RGB", (width, height), color=(245, 245, 245))
    draw = ImageDraw.Draw(img)
    draw.rectangle([15, 15, width - 15, height - 15], outline=(23, 59, 87), width=3)
    draw.text((40, 40), "PANADOL EXTRA 500mg", fill=(20, 20, 20))
    draw.text((40, 100), "BATCH NO: P12345", fill=(20, 20, 20))
    draw.text((40, 150), "MFG: 01/2026", fill=(20, 20, 20))
    draw.text((40, 200), "EXP: 01/2028", fill=(20, 20, 20))
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _extract_csrf(html: str) -> str:
    match = re.search(r'name="csrf_token"\s+value="([^"]+)"', html)
    assert match, "CSRF token not found"
    return match.group(1)


def test_allowed_extension():
    assert allowed_extension("box.jpg")
    assert allowed_extension("strip.JPEG")
    assert allowed_extension("label.png")
    assert not allowed_extension("script.exe")
    assert not allowed_extension("archive.pdf")
    assert not allowed_extension("noext")


def test_validate_and_save_rejects_disguised_file(tmp_path):
    fake = FileStorage(stream=BytesIO(b"not an image at all"), filename="fake.png")
    with pytest.raises(ValueError, match="Invalid or corrupted image"):
        validate_and_save_upload(fake, dest_dir=tmp_path)


def test_validate_and_save_rejects_bad_extension(tmp_path):
    fake = FileStorage(stream=BytesIO(b"hello"), filename="notes.txt")
    with pytest.raises(ValueError, match="Unsupported file type"):
        validate_and_save_upload(fake, dest_dir=tmp_path)


def test_resize_preserves_aspect_ratio():
    small = np.full((200, 400, 3), 200, dtype=np.uint8)
    up = resize_image(small, min_width=1000, max_width=1600)
    assert up.shape[1] == 1000
    assert abs((up.shape[1] / up.shape[0]) - 2.0) < 0.02

    large = np.full((1500, 3000, 3), 200, dtype=np.uint8)
    down = resize_image(large, min_width=900, max_width=1600)
    assert down.shape[1] == 1600
    assert abs((down.shape[1] / down.shape[0]) - 2.0) < 0.02


def test_dip_operations_and_segmentation(tmp_path):
    raw_bytes = _make_sample_medicine_label_bytes()
    orig_path = tmp_path / "sample_label.png"
    orig_path.write_bytes(raw_bytes)

    bgr = cv2.imread(str(orig_path))
    gray = to_grayscale(bgr)
    assert len(gray.shape) == 2

    den_g = remove_noise(gray, "gaussian")
    den_m = remove_noise(gray, "median")
    assert den_g.shape == gray.shape and den_m.shape == gray.shape

    clahe = enhance_contrast(den_g, "clahe")
    hist = enhance_contrast(den_g, "hist")
    assert clahe.shape == gray.shape and hist.shape == gray.shape

    otsu = apply_threshold(clahe, "otsu")
    adap = apply_threshold(clahe, "adaptive")
    assert set(np.unique(otsu)).issubset({0, 255})
    assert set(np.unique(adap)).issubset({0, 255})

    morphed = apply_morphology(otsu, "open", 2)
    assert morphed.shape == otsu.shape

    overlay, regions = detect_text_regions(bgr, clahe)
    assert overlay.shape == bgr.shape
    assert len(regions) >= 1


def test_full_preprocessing_pipeline_saves_outputs(tmp_path):
    orig = tmp_path / "orig" / "med_test.png"
    orig.parent.mkdir()
    orig.write_bytes(_make_sample_medicine_label_bytes())
    proc_dir = tmp_path / "proc"

    result = run_preprocessing_pipeline(orig, processed_dir=proc_dir, profile="auto")
    assert (proc_dir / result["enhanced_filename"]).is_file()
    assert (proc_dir / result["processed_filename"]).is_file()
    assert (proc_dir / result["segmented_filename"]).is_file()
    assert result["region_count"] >= 1
    assert len(result["applied_steps"]) == 7


def test_scan_upload_route_end_to_end():
    app = create_app()
    app.config["TESTING"] = True
    created_image_id = None
    created_files = []

    with app.test_client() as client:
        # Unauthenticated access blocked
        assert client.get("/scan").status_code == 302

        # Login as pharmacist
        login_html = client.get("/login").get_data(as_text=True)
        token = _extract_csrf(login_html)
        resp = client.post(
            "/login",
            data={"csrf_token": token, "username": "pharmacist", "password": os.getenv("PHARMACIST_PASSWORD", "Pharma@12345")},
            follow_redirects=True,
        )
        assert resp.status_code == 200

        # Open /scan page
        scan_page = client.get("/scan")
        assert scan_page.status_code == 200
        csrf = _extract_csrf(scan_page.get_data(as_text=True))

        # Upload synthetic medicine label
        img_bytes = _make_sample_medicine_label_bytes()
        upload_resp = client.post(
            "/scan/process",
            data={
                "csrf_token": csrf,
                "profile": "auto",
                "medicine_image": (BytesIO(img_bytes), "panadol_test.png"),
            },
            content_type="multipart/form-data",
        )
        assert upload_resp.status_code == 200
        body = upload_resp.get_data(as_text=True)
        assert "DIP Pipeline Previews" in body

        match = re.search(r"Scan #(\d+)", body)
        assert match, "Expected Scan #<id> in response"
        created_image_id = int(match.group(1))

        row = fetch_one("SELECT * FROM dbo.MedicineImages WHERE ImageID = ?", (created_image_id,))
        assert row is not None
        orig_name = Path(row["OriginalImagePath"]).name
        proc_name = Path(row["ProcessedImagePath"]).name
        stem = Path(orig_name).stem

        # Verify authenticated image serving works
        assert client.get(f"/uploads/original/{orig_name}").status_code == 200
        assert client.get(f"/uploads/processed/{proc_name}").status_code == 200

        # Track files for cleanup
        created_files = [
            Path(Config.UPLOAD_ORIGINAL_DIR) / orig_name,
            Path(Config.UPLOAD_PROCESSED_DIR) / f"{stem}_enhanced.png",
            Path(Config.UPLOAD_PROCESSED_DIR) / f"{stem}_processed.png",
            Path(Config.UPLOAD_PROCESSED_DIR) / f"{stem}_segmented.png",
        ]

    # Clean up test database rows and disk files so workspace stays clean
    try:
        if created_image_id is not None:
            with db_cursor() as cur:
                cur.execute(
                    "DELETE FROM dbo.AuditLogs WHERE EntityType = 'OCRResult' AND EntityID IN "
                    "(SELECT OCRID FROM dbo.OCRResults WHERE ImageID = ?)",
                    (created_image_id,),
                )
                cur.execute("DELETE FROM dbo.OCRResults WHERE ImageID = ?", (created_image_id,))
                cur.execute("DELETE FROM dbo.AuditLogs WHERE EntityType = 'MedicineImage' AND EntityID = ?", (created_image_id,))
                cur.execute("DELETE FROM dbo.MedicineImages WHERE ImageID = ?", (created_image_id,))
    finally:
        for f in created_files:
            if f.exists():
                f.unlink()


def test_generate_seven_roi_variants_and_propose_regions():
    import cv2
    from image_processing.preprocessing import generate_roi_variants
    from image_processing.segmentation import propose_text_regions

    # Create dark-background packaging image with light-colored LOT/EXP text
    img = np.full((300, 600, 3), (45, 90, 30), dtype=np.uint8)
    cv2.putText(img, "LOT HL4V", (60, 120), cv2.FONT_HERSHEY_SIMPLEX, 1.4, (220, 240, 220), 3)
    cv2.putText(img, "EXP MAY24", (60, 200), cv2.FONT_HERSHEY_SIMPLEX, 1.4, (220, 240, 220), 3)

    variants = generate_roi_variants(img, prefer_inverted=True)
    expected_keys = {
        "original_crop", "enlarged_gray", "clahe",
        "adaptive_thresh", "otsu_thresh", "inverted_gray", "morphological",
    }
    assert expected_keys == set(variants.keys())
    assert variants["enlarged_gray"].shape[1] >= img.shape[1]

    overlay, regions = propose_text_regions(img)
    assert overlay.shape == img.shape
    assert len(regions) >= 1
