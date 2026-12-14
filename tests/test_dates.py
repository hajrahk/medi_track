"""Unit tests for date parsing, normalization, ambiguity detection, and ordering."""
from image_processing.date_validator import parse_packaging_date, validate_date_order


def test_month_year_formats_expiry_uses_end_of_month():
    for raw in ("01/2028", "01-2028", "2028-01", "JAN 2028", "01/28"):
        res = parse_packaging_date(raw, role="expiry")
        assert res.normalized_date == "2028-01-31", f"Failed for {raw}"
        assert res.display_value == "2028-01"
        assert res.precision == "month_year"
        assert res.needs_verification is True
        assert res.original_text == raw


def test_month_year_february_leap_year():
    leap = parse_packaging_date("02/2028", role="expiry")
    assert leap.normalized_date == "2028-02-29"
    non_leap = parse_packaging_date("02/2027", role="expiry")
    assert non_leap.normalized_date == "2027-02-28"


def test_month_year_mfg_uses_start_of_month():
    res = parse_packaging_date("01/2026", role="mfg")
    assert res.normalized_date == "2026-01-01"
    assert res.display_value == "2026-01"
    assert res.precision == "month_year"


def test_full_day_dates_unambiguous():
    r1 = parse_packaging_date("01 JAN 2028", role="expiry")
    assert r1.normalized_date == "2028-01-01"
    assert r1.precision == "day"
    assert r1.is_ambiguous is False

    r2 = parse_packaging_date("25/12/2027", role="expiry")
    assert r2.normalized_date == "2027-12-25"
    assert r2.is_ambiguous is False

    r3 = parse_packaging_date("01/01/2028", role="expiry")
    assert r3.normalized_date == "2028-01-01"
    assert r3.is_ambiguous is False

    r4 = parse_packaging_date("2028-03-15", role="expiry")
    assert r4.normalized_date == "2028-03-15"
    assert r4.is_ambiguous is False


def test_ambiguous_numeric_date_flagged():
    res = parse_packaging_date("03/05/2028", role="expiry")
    assert res.normalized_date == "2028-05-03"
    assert res.is_ambiguous is True
    assert res.needs_verification is True


def test_invalid_date_handled_gracefully():
    res = parse_packaging_date("99/2028", role="expiry")
    assert res.normalized_date is None
    assert res.precision == "invalid"
    assert res.needs_verification is True


def test_validate_date_order():
    ok, _ = validate_date_order("2026-01-01", "2028-01-31")
    assert ok is True

    ok_bad, msg = validate_date_order("2029-01-01", "2028-01-31")
    assert ok_bad is False
    assert "cannot be later" in msg


def test_extended_packaging_date_formats_and_ocr_confusions():
    for raw in ("MAY24", "MAY 24", "05/2024", "05-2024", "2024-05"):
        res = parse_packaging_date(raw, role="expiry")
        assert res.normalized_date == "2024-05-31", f"Failed on {raw}"
        assert res.display_value == "2024-05"
        assert res.precision == "month_year"
        assert res.original_text == raw

    r_day = parse_packaging_date("01 MAY 2024", role="expiry")
    assert r_day.normalized_date == "2024-05-01" and r_day.precision == "day"

    r_ambig = parse_packaging_date("01/05/2024", role="expiry")
    assert r_ambig.normalized_date == "2024-05-01" and r_ambig.is_ambiguous is True

    r_2028 = parse_packaging_date("MAY 2028", role="expiry")
    assert r_2028.normalized_date == "2028-05-31"

    # Contextual OCR digit confusion cleanup (flagged for verification)
    r_inkjet = parse_packaging_date("MAY2Y", role="expiry")
    assert r_inkjet.normalized_date == "2024-05-31"
    assert r_inkjet.ocr_corrected is True
    assert r_inkjet.needs_verification is True
    assert r_inkjet.original_text == "MAY2Y"

    r_o_zero = parse_packaging_date("O5/2O28", role="expiry")
    assert r_o_zero.normalized_date == "2028-05-31"
    assert r_o_zero.ocr_corrected is True
