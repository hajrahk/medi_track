"""Context-aware OCR text parser for medicine name, batch/lot, manufacturing & expiry dates."""
import re

from image_processing.date_validator import MONTH_MAP, parse_packaging_date, validate_date_order

_MONTH_PAT = "|".join(sorted(MONTH_MAP.keys(), key=len, reverse=True))
_DIG = r"[0-9OISBZL]"
_YEAR_DIG = r"[0-9OISBZLYU]"

# Matches clean dates AND dates with common OCR digit confusions (O/0, I/1, S/5, B/8, inkjet 4/Y/U)
DATE_TOKEN_RE = re.compile(
    rf"\b(?:"
    rf"\d{{4}}[-/.]\d{{1,2}}(?:[-/.]\d{{1,2}})?"
    rf"|\d{{1,2}}[-/.]\d{{1,2}}[-/.]\d{{2,4}}"
    rf"|\d{{1,2}}[-/.]\d{{2,4}}"
    rf"|{_DIG}{{1,2}}[-/.]{_DIG}{{2,4}}"
    rf"|\d{{1,2}}[\s\-/.]+(?:{_MONTH_PAT})[\s\-/.]*{_YEAR_DIG}{{2,4}}"
    rf"|(?:{_MONTH_PAT})[\s\-/.]+\d{{1,2}}[,\s\-/.]+{_YEAR_DIG}{{2,4}}"
    rf"|(?:{_MONTH_PAT})[\s\-/.]*{_YEAR_DIG}{{2,4}}"
    rf")\b",
    re.IGNORECASE,
)

EXP_LABEL_RE = re.compile(
    r"\b(?:EXP(?:IRY)?(?:\s*DATE)?|USE\s*BEFORE|USE\s*BY|BEST\s*BEFORE|ED)\b\s*[:#\-./]?\s*",
    re.IGNORECASE,
)

MFG_LABEL_RE = re.compile(
    r"\b(?:MFG(?:\s*DATE)?|MFD(?:\s*DATE)?|MANUFACTURED(?:\s*ON|\s*DATE)?|MFR\s*DATE|DOM)\b\s*[:#\-./]?\s*",
    re.IGNORECASE,
)

BATCH_LABEL_RE = re.compile(
    r"\b(?:BATCH(?:\s*NO\.?|\s*#)?|B\.?\s*NO\.?|LOT(?:\s*NO\.?|\s*#)?|BN)\b\s*[:#\-./]?\s*([A-Z0-9][A-Z0-9\-/]{1,24})",
    re.IGNORECASE,
)

BATCH_LABEL_ONLY_RE = re.compile(
    r"\b(?:BATCH(?:\s*NO\.?)?|B\.?\s*NO\.?|LOT(?:\s*NO\.?)?|BN)\s*[:#\-./]?\s*$",
    re.IGNORECASE,
)

STRENGTH_RE = re.compile(
    r"\b(\d+(?:\.\d+)?\s*(?:mg|mcg|g|ml|iu|%)(?:\s*/\s*\d+(?:\.\d+)?\s*(?:mg|mcg|g|ml|iu|%))?)\b",
    re.IGNORECASE,
)

DOSAGE_FORM_RE = re.compile(
    r"\b(Tablets?|Caplets?|Capsules?|Syrup|Suspension|Injection|Cream|Ointment|Gel|Drops|Inhaler|Powder|Sachet|Solution)\b",
    re.IGNORECASE,
)

PACK_SIZE_RE = re.compile(
    r"\b(\d+\s*(?:Tablets?|Caplets?|Capsules?|Strips?|Vials?|Ampoules?|Sachets?|ml|g))\b",
    re.IGNORECASE,
)

# Boilerplate / legal / non-title packaging lines that should never be guessed as Medicine Name
_IGNORE_NAME_RE = re.compile(
    r"\b(?:BATCH|LOT|MFG|MFD|EXP|EXPIRY|USE\s*BEFORE|STORE|KEEP\s*OUT|CHILDREN|"
    r"DOSAGE|COMPOSITION|INDICATIONS|MANUFACTURED|REG\s*NO|DRAP|PRICE|MRP|RS\.|PKR|"
    r"PRESCRIPTION|WARNING|CAUTION|FOR\s*ORAL|EACH\s*TABLET|CONTAINS|DIST\.?\s*BY|"
    r"TRADEMARK|LICENSED|HEALTHCARE|WARREN|CONSUMER)\b",
    re.IGNORECASE,
)

_BATCH_STOPWORDS = {"NO", "DATE", "NUMBER", "EXP", "EXPIRY", "MFG", "MFD", "LOT", "BATCH"}


def _is_barcode_number(token: str) -> bool:
    """Reject barcode-like pure numeric sequences (>= 8 digits) as batch numbers."""
    digits_only = re.sub(r"[\s\-]", "", token)
    return digits_only.isdigit() and len(digits_only) >= 8


def _extract_labeled_date(lines: list[str], label_re: re.Pattern) -> str | None:
    """Find a date immediately after a label on the same line, or on the next line."""
    for idx, line in enumerate(lines):
        m = label_re.search(line)
        if not m:
            continue
        tail = line[m.end():]
        dm = DATE_TOKEN_RE.search(tail)
        if dm:
            return dm.group(0).strip()
        if idx + 1 < len(lines):
            dm_next = DATE_TOKEN_RE.search(lines[idx + 1])
            if dm_next:
                return dm_next.group(0).strip()
    return None


def _extract_batch_number(lines: list[str]) -> str | None:
    for idx, line in enumerate(lines):
        m = BATCH_LABEL_RE.search(line)
        if m:
            candidate = m.group(1).strip().rstrip(".,;:")
            if (
                len(candidate) >= 3
                and candidate.upper() not in _BATCH_STOPWORDS
                and not _is_barcode_number(candidate)
            ):
                return candidate.upper()
        if BATCH_LABEL_ONLY_RE.search(line) and idx + 1 < len(lines):
            nxt = re.match(r"^\s*([A-Z0-9][A-Z0-9\-/]{2,24})\b", lines[idx + 1], re.IGNORECASE)
            if nxt:
                cand = nxt.group(1).strip().rstrip(".,;:")
                if cand.upper() not in _BATCH_STOPWORDS and not _is_barcode_number(cand):
                    return cand.upper()
    return None


def _extract_medicine_name(
    lines: list[str],
    known_names: list[str] | None = None,
    prominent_lines: list[str] | None = None,
) -> str | None:
    """Identify the medicine name using catalogue match first, then prominent title text."""
    all_lines = (prominent_lines or []) + lines
    full_text_upper = " ".join(all_lines).upper()
    if known_names:
        for name in sorted(known_names, key=len, reverse=True):
            if name and name.upper() in full_text_upper:
                return name

    # Search prominent (largest-font) lines first, then all lines
    for source in (prominent_lines or [], lines):
        for line in source:
            cleaned = re.sub(r"[^A-Za-z0-9\s\-+]", " ", line).strip()
            cleaned = re.sub(r"\s+", " ", cleaned)
            if len(cleaned) < 4:
                continue
            if _IGNORE_NAME_RE.search(cleaned):
                continue
            if DATE_TOKEN_RE.fullmatch(cleaned):
                continue
            if _is_barcode_number(cleaned):
                continue
            name_part = STRENGTH_RE.sub("", cleaned)
            name_part = DOSAGE_FORM_RE.sub("", name_part)
            name_part = re.sub(r"\s+", " ", name_part).strip(" -+")
            # Require at least one word with >= 4 letters (filters short OCR noise like "Tomy Ri")
            alpha_words = [w for w in name_part.split() if w.isalpha()]
            if not alpha_words or max(len(w) for w in alpha_words) < 4:
                continue
            if len(name_part) >= 4:
                return name_part.title() if name_part.isupper() else name_part
    return None


def _estimate_field_confidence(value: str | None, words: list[dict] | None) -> float | None:
    """Estimate field-level OCR confidence by matching tokens against word confidences (ignoring -1)."""
    if not value or not words:
        return None
    tokens = [t.upper() for t in re.split(r"[\s\-/:]+", value) if len(t) >= 2]
    if not tokens:
        return None
    matched_confs = []
    for w in words:
        wtxt = (w.get("text") or "").upper()
        conf = w.get("conf")
        if conf is None or conf < 0:
            continue
        if any(tok in wtxt or wtxt in tok for tok in tokens if len(wtxt) >= 2):
            matched_confs.append(float(conf))
    if not matched_confs:
        return None
    return round(sum(matched_confs) / len(matched_confs), 1)


def score_parsed_result(parsed: dict) -> int:
    """Score an OCR pass by domain field relevance (NOT blindly by raw confidence)."""
    score = 0
    if parsed.get("expiry_date_iso"):
        score += 45
        if not (parsed.get("expiry_date_meta") or {}).get("ocr_corrected"):
            score += 5
    if parsed.get("batch_number"):
        score += 35
        # Slight bonus if batch has both letters and digits (typical pharma batch format)
        bn = parsed["batch_number"]
        if any(c.isalpha() for c in bn) and any(c.isdigit() for c in bn):
            score += 5
    if parsed.get("manufacturing_date_iso"):
        score += 20
    if parsed.get("medicine_name"):
        score += 15
    if parsed.get("strength"):
        score += 5
    return score


def parse_ocr_text(
    raw_text: str,
    known_medicine_names: list[str] | None = None,
    words: list[dict] | None = None,
    prominent_lines: list[str] | None = None,
) -> dict:
    """Extract structured medicine and batch fields from raw OCR text.

    Never assumes the first date found is the expiry date; relies on nearby labels.
    Never treats barcode numbers as batch numbers.
    Marks missing, low-confidence, or uncertain fields clearly for human verification.
    """
    lines = [ln.strip() for ln in (raw_text or "").splitlines() if ln.strip()]

    medicine_name = _extract_medicine_name(lines, known_medicine_names, prominent_lines=prominent_lines)
    batch_number = _extract_batch_number(lines)
    raw_mfg = _extract_labeled_date(lines, MFG_LABEL_RE)
    raw_exp = _extract_labeled_date(lines, EXP_LABEL_RE)

    mfg_parsed = parse_packaging_date(raw_mfg, role="mfg") if raw_mfg else None
    exp_parsed = parse_packaging_date(raw_exp, role="expiry") if raw_exp else None

    full_text = "\n".join(lines)
    strength_m = STRENGTH_RE.search(full_text)
    dosage_m = DOSAGE_FORM_RE.search(full_text)
    pack_m = PACK_SIZE_RE.search(full_text)

    field_confidences = {
        "medicine_name": _estimate_field_confidence(medicine_name, words),
        "batch_number": _estimate_field_confidence(batch_number, words),
        "manufacturing_date": _estimate_field_confidence(raw_mfg, words),
        "expiry_date": _estimate_field_confidence(raw_exp, words),
    }

    missing_fields = []
    uncertain_fields = []
    warnings = []

    if not medicine_name:
        missing_fields.append("medicine_name")
    elif field_confidences["medicine_name"] is not None and field_confidences["medicine_name"] < 70:
        uncertain_fields.append("medicine_name")

    if not batch_number:
        missing_fields.append("batch_number")
    else:
        bc = field_confidences["batch_number"]
        if bc is not None and bc < 75:
            uncertain_fields.append("batch_number")
            warnings.append(f"Batch number '{batch_number}' has moderate/low OCR confidence ({bc}%) — verify exact characters.")

    if not raw_mfg:
        missing_fields.append("manufacturing_date")
    elif mfg_parsed and mfg_parsed.precision == "invalid":
        warnings.append(f"Manufacturing date could not be normalized: {mfg_parsed.note}")
        uncertain_fields.append("manufacturing_date")
    elif mfg_parsed and mfg_parsed.needs_verification:
        warnings.append(f"Manufacturing date: {mfg_parsed.note}")
        uncertain_fields.append("manufacturing_date")

    if not raw_exp:
        missing_fields.append("expiry_date")
        unlabeled = DATE_TOKEN_RE.findall(full_text)
        if unlabeled:
            warnings.append(
                f"Found unlabeled date(s) ({', '.join(unlabeled[:3])}) without an EXP label; please verify manually."
            )
    elif exp_parsed and exp_parsed.precision == "invalid":
        warnings.append(f"Expiry date could not be normalized: {exp_parsed.note}")
        uncertain_fields.append("expiry_date")
    elif exp_parsed and exp_parsed.needs_verification:
        warnings.append(f"Expiry date: {exp_parsed.note}")
        uncertain_fields.append("expiry_date")

    mfg_iso = mfg_parsed.normalized_date if mfg_parsed else None
    exp_iso = exp_parsed.normalized_date if exp_parsed else None
    order_ok, order_msg = validate_date_order(mfg_iso, exp_iso)
    if not order_ok:
        warnings.append(order_msg)

    return {
        "medicine_name": medicine_name,
        "batch_number": batch_number,
        "manufacturing_date": mfg_parsed.display_value if mfg_parsed else None,
        "manufacturing_date_iso": mfg_iso,
        "manufacturing_date_raw": raw_mfg,
        "manufacturing_date_meta": mfg_parsed.to_dict() if mfg_parsed else None,
        "expiry_date": exp_parsed.display_value if exp_parsed else None,
        "expiry_date_iso": exp_iso,
        "expiry_date_raw": raw_exp,
        "expiry_date_meta": exp_parsed.to_dict() if exp_parsed else None,
        "strength": strength_m.group(1).strip() if strength_m else None,
        "dosage_form": dosage_m.group(1).rstrip("s").title() if dosage_m else None,
        "pack_size": pack_m.group(1).strip() if pack_m else None,
        "field_confidences": field_confidences,
        "missing_fields": missing_fields,
        "uncertain_fields": uncertain_fields,
        "warnings": warnings,
        "needs_verification": True,
        "verification_status": "Pending",
    }
