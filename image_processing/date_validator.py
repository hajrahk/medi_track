"""Date parsing, normalization, OCR character disambiguation, ambiguity detection, and validation."""
import calendar
from dataclasses import dataclass
from datetime import date
import re

MONTH_MAP = {
    "JAN": 1, "JANUARY": 1,
    "FEB": 2, "FEBRUARY": 2,
    "MAR": 3, "MARCH": 3,
    "APR": 4, "APRIL": 4,
    "MAY": 5,
    "JUN": 6, "JUNE": 6,
    "JUL": 7, "JULY": 7,
    "AUG": 8, "AUGUST": 8,
    "SEP": 9, "SEPT": 9, "SEPTEMBER": 9,
    "OCT": 10, "OCTOBER": 10,
    "NOV": 11, "NOVEMBER": 11,
    "DEC": 12, "DECEMBER": 12,
}

_MONTH_NAMES_RE = "|".join(sorted(MONTH_MAP.keys(), key=len, reverse=True))

# Contextual digit-only OCR confusion map (applied ONLY to numeric portions of date tokens)
# Includes open-top inkjet '4' often read as 'Y' or 'U' in stamped expiry dates.
_DIGIT_CONFUSIONS = str.maketrans({
    "O": "0",
    "Q": "0",
    "D": "0",
    "I": "1",
    "L": "1",
    "S": "5",
    "B": "8",
    "Z": "2",
    "Y": "4",
    "U": "4",
})


@dataclass
class ParsedDate:
    original_text: str
    normalized_date: str | None      # YYYY-MM-DD for SQL Server DATE storage
    display_value: str | None        # YYYY-MM for month_year, YYYY-MM-DD for day
    precision: str                   # 'day' | 'month_year' | 'invalid'
    is_ambiguous: bool = False
    needs_verification: bool = False
    ocr_corrected: bool = False
    note: str = ""

    def to_dict(self) -> dict:
        return {
            "original_text": self.original_text,
            "normalized_date": self.normalized_date,
            "display_value": self.display_value,
            "precision": self.precision,
            "is_ambiguous": self.is_ambiguous,
            "needs_verification": self.needs_verification,
            "ocr_corrected": self.ocr_corrected,
            "note": self.note,
        }


def _expand_year(year_str: str) -> int:
    y = int(year_str)
    if len(year_str) == 2:
        return 2000 + y if y <= 79 else 1900 + y
    return y


def _safe_date(y: int, m: int, d: int) -> date | None:
    if not (1990 <= y <= 2100 and 1 <= m <= 12):
        return None
    max_d = calendar.monthrange(y, m)[1]
    if not (1 <= d <= max_d):
        return None
    return date(y, m, d)


def _fix_numeric_ocr(text: str) -> tuple[str, bool]:
    """Fix common OCR confusions (O->0, I->1, S->5, B->8) in numeric segments only.

    Preserves alphabetic month names like MAY, JAN, DEC intact.
    """
    # If token starts with or contains a month name, only clean the numeric part around it
    m_mon = re.search(rf"({_MONTH_NAMES_RE})", text)
    if m_mon:
        prefix = text[:m_mon.start()].translate(_DIGIT_CONFUSIONS)
        suffix = text[m_mon.end():].translate(_DIGIT_CONFUSIONS)
        cleaned = f"{prefix}{m_mon.group(1)}{suffix}"
    else:
        cleaned = text.translate(_DIGIT_CONFUSIONS)
    return cleaned, cleaned != text


def _parse_clean_date(text: str, original_raw: str, role: str, ocr_corrected: bool) -> ParsedDate | None:
    corr_suffix = " (OCR digit disambiguation applied — verify printed date.)" if ocr_corrected else ""

    # 1. YYYY-MM-DD or YYYY/MM/DD
    m = re.fullmatch(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", text)
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        dt = _safe_date(y, mo, d)
        if dt:
            return ParsedDate(
                original_raw, dt.isoformat(), dt.isoformat(), "day",
                needs_verification=ocr_corrected, ocr_corrected=ocr_corrected, note=corr_suffix.strip(),
            )

    # 2. DD MON YYYY (e.g., 01 JAN 2028, 01 MAY 2024, 15-AUG-27)
    m = re.fullmatch(rf"(\d{{1,2}})[\s\-/.]+({_MONTH_NAMES_RE})[\s\-/.]*(\d{{2,4}})", text)
    if m:
        d, mo, y = int(m.group(1)), MONTH_MAP[m.group(2)], _expand_year(m.group(3))
        dt = _safe_date(y, mo, d)
        if dt:
            return ParsedDate(
                original_raw, dt.isoformat(), dt.isoformat(), "day",
                needs_verification=ocr_corrected, ocr_corrected=ocr_corrected, note=corr_suffix.strip(),
            )

    # 3. MON DD YYYY (e.g., JAN 01 2028)
    m = re.fullmatch(rf"({_MONTH_NAMES_RE})[\s\-/.]+(\d{{1,2}})[,\s\-/.]+(\d{{2,4}})", text)
    if m:
        mo, d, y = MONTH_MAP[m.group(1)], int(m.group(2)), _expand_year(m.group(3))
        dt = _safe_date(y, mo, d)
        if dt:
            return ParsedDate(
                original_raw, dt.isoformat(), dt.isoformat(), "day",
                needs_verification=ocr_corrected, ocr_corrected=ocr_corrected, note=corr_suffix.strip(),
            )

    # 4. MON YYYY or MONYY or MON YY (e.g., MAY24, MAY 24, MAY 2028, JAN-2028)
    m = re.fullmatch(rf"({_MONTH_NAMES_RE})[\s\-/.]*(\d{{2,4}})", text)
    if m:
        mo, y = MONTH_MAP[m.group(1)], _expand_year(m.group(2))
        day = calendar.monthrange(y, mo)[1] if role == "expiry" else 1
        dt = _safe_date(y, mo, day)
        if dt:
            rule = "end of month" if role == "expiry" else "start of month"
            return ParsedDate(
                original_text=original_raw,
                normalized_date=dt.isoformat(),
                display_value=f"{y:04d}-{mo:02d}",
                precision="month_year",
                needs_verification=True,
                ocr_corrected=ocr_corrected,
                note=f"Month/year only; normalized to {rule} ({dt.isoformat()}).{corr_suffix}",
            )

    # 5. DD/MM/YYYY or MM/DD/YYYY (e.g., 01/05/2024, 25-12-2027)
    m = re.fullmatch(r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{2,4})", text)
    if m:
        a, b, y = int(m.group(1)), int(m.group(2)), _expand_year(m.group(3))
        ambiguous = False
        note = corr_suffix.strip()
        if a > 12 and b <= 12:
            d, mo = a, b
        elif b > 12 and a <= 12:
            mo, d = a, b
        elif a == b and a <= 12:
            d, mo = a, b
        elif a <= 12 and b <= 12:
            d, mo = a, b
            ambiguous = True
            note = f"Ambiguous numeric date (DD/MM vs MM/DD); interpreted as DD/MM — please verify.{corr_suffix}"
        else:
            d, mo = 0, 0
        dt = _safe_date(y, mo, d)
        if dt:
            return ParsedDate(
                original_text=original_raw,
                normalized_date=dt.isoformat(),
                display_value=dt.isoformat(),
                precision="day",
                is_ambiguous=ambiguous,
                needs_verification=ambiguous or ocr_corrected,
                ocr_corrected=ocr_corrected,
                note=note,
            )

    # 6. YYYY-MM or YYYY/MM (e.g., 2024-05)
    m = re.fullmatch(r"(\d{4})[-/.](\d{1,2})", text)
    if m:
        y, mo = int(m.group(1)), int(m.group(2))
        if 1 <= mo <= 12:
            day = calendar.monthrange(y, mo)[1] if role == "expiry" else 1
            dt = _safe_date(y, mo, day)
            if dt:
                rule = "end of month" if role == "expiry" else "start of month"
                return ParsedDate(
                    original_text=original_raw,
                    normalized_date=dt.isoformat(),
                    display_value=f"{y:04d}-{mo:02d}",
                    precision="month_year",
                    needs_verification=True,
                    ocr_corrected=ocr_corrected,
                    note=f"Month/year only; normalized to {rule} ({dt.isoformat()}).{corr_suffix}",
                )

    # 7. MM/YYYY, MM-YYYY, MM/YY (e.g., 05/2024, 05-2024, 01/28)
    m = re.fullmatch(r"(\d{1,2})[-/.](\d{2,4})", text)
    if m:
        mo, y = int(m.group(1)), _expand_year(m.group(2))
        if 1 <= mo <= 12:
            day = calendar.monthrange(y, mo)[1] if role == "expiry" else 1
            dt = _safe_date(y, mo, day)
            if dt:
                rule = "end of month" if role == "expiry" else "start of month"
                return ParsedDate(
                    original_text=original_raw,
                    normalized_date=dt.isoformat(),
                    display_value=f"{y:04d}-{mo:02d}",
                    precision="month_year",
                    needs_verification=True,
                    ocr_corrected=ocr_corrected,
                    note=f"Month/year only; normalized to {rule} ({dt.isoformat()}).{corr_suffix}",
                )

    return None


def parse_packaging_date(raw: str | None, role: str = "expiry") -> ParsedDate:
    """Parse and normalize a printed packaging date, with contextual OCR digit cleanup fallback."""
    if not raw or not raw.strip():
        return ParsedDate(
            original_text="",
            normalized_date=None,
            display_value=None,
            precision="invalid",
            needs_verification=True,
            note="Missing date",
        )

    original = raw.strip()
    text = re.sub(r"\s+", " ", original.upper()).strip(".,;:")

    # First try exact parsing without modifying any characters
    direct = _parse_clean_date(text, original, role, ocr_corrected=False)
    if direct:
        return direct

    # Second try contextual digit-only OCR confusion cleanup (O->0, I->1, S->5, B->8)
    fixed, changed = _fix_numeric_ocr(text)
    if changed:
        cleaned = _parse_clean_date(fixed, original, role, ocr_corrected=True)
        if cleaned:
            return cleaned

    return ParsedDate(
        original_text=original,
        normalized_date=None,
        display_value=None,
        precision="invalid",
        needs_verification=True,
        note=f"Unrecognized date format: '{original}'",
    )


def validate_date_order(mfg_iso: str | None, exp_iso: str | None) -> tuple[bool, str]:
    """Ensure manufacturing date is not later than expiry date."""
    if not mfg_iso or not exp_iso:
        return True, ""
    try:
        mfg_d = date.fromisoformat(mfg_iso)
        exp_d = date.fromisoformat(exp_iso)
    except ValueError:
        return False, "Invalid ISO date format."
    if mfg_d > exp_d:
        return False, f"Manufacturing date ({mfg_iso}) cannot be later than expiry date ({exp_iso})."
    return True, ""
