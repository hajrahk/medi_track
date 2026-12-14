"""Unit tests for OCR text parsing and structured field extraction."""
from image_processing.text_parser import parse_ocr_text


def test_standard_panadol_label():
    raw = """
    PANADOL EXTRA 500mg
    100 Tablets
    BATCH NO: P12345
    MFG DATE: 01/2026
    EXP DATE: 01/2028
    """
    parsed = parse_ocr_text(raw, known_medicine_names=["Panadol Extra", "Augmentin"])
    assert parsed["medicine_name"] == "Panadol Extra"
    assert parsed["batch_number"] == "P12345"
    assert parsed["manufacturing_date"] == "2026-01"
    assert parsed["manufacturing_date_iso"] == "2026-01-01"
    assert parsed["expiry_date"] == "2028-01"
    assert parsed["expiry_date_iso"] == "2028-01-31"
    assert parsed["strength"] == "500mg"
    assert parsed["dosage_form"] == "Tablet"
    assert parsed["pack_size"] == "100 Tablets"
    assert parsed["missing_fields"] == []


def test_label_variations_lot_mfd_use_before():
    raw = """
    KEEP OUT OF REACH OF CHILDREN
    AUGMENTIN 625mg Tablets
    LOT NO: AUG-9921
    MFD: 15 JAN 2026
    USE BEFORE: 15 JAN 2028
    """
    parsed = parse_ocr_text(raw)
    assert parsed["medicine_name"] == "Augmentin"
    assert parsed["batch_number"] == "AUG-9921"
    assert parsed["manufacturing_date_iso"] == "2026-01-15"
    assert parsed["expiry_date_iso"] == "2028-01-15"


def test_does_not_assume_first_unlabeled_date_is_expiry():
    raw = """
    BRUFEN 400mg
    01/2026
    01/2028
    """
    parsed = parse_ocr_text(raw)
    assert parsed["expiry_date"] is None
    assert "expiry_date" in parsed["missing_fields"]
    assert any("unlabeled date" in w.lower() for w in parsed["warnings"])


def test_multiline_label_and_value():
    raw = """
    RISEK 20mg
    BATCH NO:
    RSK-4401
    EXPIRY
    DEC 2027
    """
    parsed = parse_ocr_text(raw)
    assert parsed["medicine_name"] == "Risek"
    assert parsed["batch_number"] == "RSK-4401"
    assert parsed["expiry_date"] == "2027-12"
    assert parsed["expiry_date_iso"] == "2027-12-31"


def test_mfg_after_expiry_produces_warning():
    raw = """
    RIGIX 10mg
    BATCH: RGX-11
    MFG: 06/2029
    EXP: 06/2027
    """
    parsed = parse_ocr_text(raw)
    assert any("cannot be later" in w for w in parsed["warnings"])


def test_compact_month_year_like_excedrin_box():
    raw = """
    EXCEDRIN
    EXTRA STRENGTH
    LOT HL4V
    EXP MAY24
    """
    parsed = parse_ocr_text(raw)
    assert parsed["medicine_name"] == "Excedrin"
    assert parsed["batch_number"] == "HL4V"
    assert parsed["expiry_date"] == "2024-05"
    assert parsed["expiry_date_iso"] == "2024-05-31"
    assert parsed["expiry_date_raw"] == "MAY24"


def test_barcode_numbers_not_classified_as_batch():
    raw = """
    EXCEDRIN EXTRA STRENGTH
    BATCH NO: 00672000248
    3 00672 00024 8
    EXP MAY 24
    """
    parsed = parse_ocr_text(raw)
    assert parsed["batch_number"] is None
    assert "batch_number" in parsed["missing_fields"]
    assert parsed["expiry_date_iso"] == "2024-05-31"


def test_missing_text_and_low_confidence_flagged():
    empty = parse_ocr_text("")
    assert set(empty["missing_fields"]) == {"medicine_name", "batch_number", "manufacturing_date", "expiry_date"}

    words = [{"text": "HL4V", "conf": 52.0}, {"text": "MAY24", "conf": 88.0}]
    parsed = parse_ocr_text("LOT HL4V\nEXP MAY24", words=words)
    assert parsed["batch_number"] == "HL4V"
    assert parsed["field_confidences"]["batch_number"] == 52.0
    assert "batch_number" in parsed["uncertain_fields"]
    assert parsed["expiry_date_iso"] == "2024-05-31"
