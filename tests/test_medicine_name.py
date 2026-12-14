"""Unit and integration tests for the independent Medicine Name Recognition Pipeline."""
from pathlib import Path

import numpy as np
import pytest

from config import Config
from image_processing.medicine_name_extractor import (
    extract_medicine_name,
    generate_medicine_name_full_variants,
    parse_medicine_name_from_text,
    suggest_catalogue_matches,
)
from image_processing.text_extraction import is_tesseract_available, run_multi_pass_ocr


def test_parse_medicine_name_separates_product_and_variant():
    parsed = parse_medicine_name_from_text("EXCEDRIN\nEXTRA STRENGTH\n100 CAPLETS")
    assert parsed["medicine_name"] == "Excedrin"
    assert parsed["product_variant"] == "Extra Strength"
    assert parsed["full_product_name"] == "Excedrin Extra Strength"
    assert parsed["dosage_form"] == "Caplet"


def test_parse_medicine_name_rejects_generic_and_count_only_text():
    for noise in ("TABLETS", "EXTRA STRENGTH", "100 COUNT", "LOT HL4V\nEXP MAY24", "Dist. by GSK Consumer Healthcare"):
        parsed = parse_medicine_name_from_text(noise)
        assert parsed["medicine_name"] is None, f"Should not treat '{noise}' as a medicine name"


def test_fuzzy_catalogue_matching_is_advisory_and_scored():
    catalogue = [
        {"MedicineID": 1, "MedicineName": "Panadol Extra", "Strength": "500mg/65mg", "DosageForm": "Tablet"},
        {"MedicineID": 2, "MedicineName": "Augmentin", "Strength": "625mg", "DosageForm": "Tablet"},
        {"MedicineID": 3, "MedicineName": "Brufen", "Strength": "400mg", "DosageForm": "Tablet"},
    ]
    matches = suggest_catalogue_matches("Panadol Extr", catalogue)
    assert len(matches) >= 1
    assert matches[0]["medicine_name"] == "Panadol Extra"
    assert matches[0]["match_score"] >= 85.0

    no_match = suggest_catalogue_matches("Excedrin", catalogue, min_score=70.0)
    assert no_match == []


def test_generate_full_variants_for_medicine_name():
    img = np.full((240, 500, 3), 240, dtype=np.uint8)
    variants = generate_medicine_name_full_variants(img)
    expected = {"original", "resized", "grayscale", "clahe", "sharpened", "adaptive_thresh", "otsu_thresh"}
    assert expected == set(variants.keys())
    assert variants["resized"].shape[1] >= 1400


def test_excedrin_real_image_extracts_name_independently_of_lot_exp():
    if not is_tesseract_available():
        pytest.skip("Tesseract OCR not installed")

    excedrin_path = Path(Config.UPLOAD_ORIGINAL_DIR) / "686794c1b9f8495dbd86a08c822c6c00.jpg"
    if not excedrin_path.is_file():
        pytest.skip("Uploaded Excedrin image not present")

    # 1. Independent Medicine Name pipeline
    med_res = extract_medicine_name(excedrin_path)
    assert med_res["status"] == "completed"
    assert med_res["medicine_name"] == "Excedrin"
    assert med_res["needs_verification"] is True
    assert med_res["roi_filename"] is not None
    assert med_res["prominent_overlay_filename"] is not None
    assert any(c["selected"] for c in med_res["candidates"])

    # 2. Existing LOT/EXP pipeline continues working independently
    lot_res = run_multi_pass_ocr(excedrin_path)
    assert lot_res["parsed"]["batch_number"] is not None and lot_res["parsed"]["batch_number"].startswith("HL")
    assert lot_res["parsed"]["expiry_date_iso"] == "2024-05-31"
