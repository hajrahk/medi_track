"""Independent Medicine Name Recognition Pipeline (separate from LOT/EXP extraction).

Analyzes full original image, multiple full-image variants (grayscale, CLAHE, sharpened,
adaptive/Otsu thresholds), and prominent product-name regions (with automatic
minAreaRect perspective/angle deskewing) across multiple Tesseract PSM modes.
"""
from difflib import SequenceMatcher
import json
from pathlib import Path
import re

import cv2
import numpy as np
import pytesseract
from pytesseract import Output

from config import Config
from image_processing.enhancement import apply_threshold, enhance_contrast
from image_processing.image_loader import load_cv_image, save_cv_image
from image_processing.preprocessing import resize_image, to_grayscale
from image_processing.segmentation import _is_barcode_like, crop_region
from image_processing.text_extraction import resolve_tesseract_cmd

# Product variant phrases (retained as variant, NEVER mistaken for the core medicine name alone)
VARIANT_PATTERNS = [
    r"EXTRA\s+STRENGTH",
    r"MAXIMUM\s+STRENGTH",
    r"FAST\s+ACTING",
    r"EXTENDED\s+RELEASE",
    r"SUSTAINED\s+RELEASE",
    r"DOUBLE\s+STRENGTH",
    r"EXTRA",
    r"PLUS",
    r"FORTE",
    r"ADVANCE",
    r"RAPID",
    r"JUNIOR",
    r"MAX",
    r"PRO",
    r"DS",
    r"SR",
    r"XR",
    r"CR",
]
_VARIANT_RE = re.compile(r"\b(" + "|".join(VARIANT_PATTERNS) + r")\b", re.IGNORECASE)

_STRENGTH_RE = re.compile(
    r"\b(\d+(?:\.\d+)?\s*(?:mg|mcg|g|ml|iu|%)(?:\s*/\s*\d+(?:\.\d+)?\s*(?:mg|mcg|g|ml|iu|%))?)\b",
    re.IGNORECASE,
)

_DOSAGE_FORM_RE = re.compile(
    r"\b(Tablets?|Caplets?|Capsules?|Syrup|Suspension|Injection|Cream|Ointment|Gel|Drops|Inhaler|Powder|Sachet|Solution|Lozenges?|Softgels?)\b",
    re.IGNORECASE,
)

_PACK_COUNT_RE = re.compile(
    r"\b\d+\s*(?:COUNT|CT|TABLETS?|CAPLETS?|CAPSULES?|STRIPS?|VIALS?|SACHETS?|ML|G)\b",
    re.IGNORECASE,
)

# Words that represent marketing, manufacturer, legal, or batch/expiry metadata — not a medicine name
_NON_MEDICINE_RE = re.compile(
    r"\b(?:BATCH|LOT|MFG|MFD|EXP|EXPIRY|USE\s*BEFORE|BEST\s*BEFORE|STORE|KEEP\s*OUT|CHILDREN|"
    r"DOSAGE|COMPOSITION|INDICATIONS|MANUFACTURED|REG\s*NO|DRAP|PRICE|MRP|RS\.|PKR|"
    r"PRESCRIPTION|WARNING|CAUTION|FOR\s*ORAL|EACH\s*TABLET|CONTAINS|DIST\.?\s*BY|"
    r"TRADEMARK|TRADEMARKS|LICENSED|LICENSOR|HEALTHCARE|CONSUMER|WARREN|PHARMACEUTICALS?|"
    r"LABORATORIES|PAIN\s*RELIEVER|FEVER\s*REDUCER|ACTIVE\s*INGREDIENTS?|DIRECTIONS|"
    r"COUNT|CAPLETS?|TABLETS?|CAPSULES?|SYRUP|SUSPENSION|INJECTION|CREAM|OINTMENT|DROPS)\b",
    re.IGNORECASE,
)

# Standalone words that cannot be a medicine name by themselves
_STOP_ONLY_WORDS = {
    "EXTRA", "STRENGTH", "MAXIMUM", "FAST", "ACTING", "PLUS", "FORTE", "MAX", "PRO",
    "TABLET", "TABLETS", "CAPLET", "CAPLETS", "CAPSULE", "CAPSULES", "COUNT", "PAIN",
    "RELIEVER", "RELIEF", "ORAL", "DAILY", "BRAND", "NEW", "PACK", "BOX", "STRIP",
    "LOT", "BATCH", "EXP", "MFG", "MFD", "DATE", "NO", "THE", "AND", "FOR", "WITH",
}


def generate_medicine_name_full_variants(bgr_image: np.ndarray) -> dict[str, np.ndarray]:
    """Generate full-image variants tailored for prominent product-name recognition.

    Avoids destructive binarization on primary passes so colored/stylized brand fonts stay intact.
    """
    resized = resize_image(bgr_image, min_width=1400, max_width=1800)
    gray = to_grayscale(resized)
    clahe = enhance_contrast(gray, method="clahe")
    # Unsharp mask sharpening improves stylized/slightly blurry front-of-box typography
    blurred = cv2.GaussianBlur(clahe, (0, 0), 2.0)
    sharpened = cv2.addWeighted(clahe, 1.6, blurred, -0.6, 0)
    adaptive = apply_threshold(clahe, method="adaptive")
    otsu = apply_threshold(clahe, method="otsu")

    return {
        "original": bgr_image.copy(),
        "resized": resized,
        "grayscale": gray,
        "clahe": clahe,
        "sharpened": sharpened,
        "adaptive_thresh": adaptive,
        "otsu_thresh": otsu,
    }


def _deskew_contour_crop(bgr_image: np.ndarray, contour: np.ndarray, pad: int = 20) -> tuple[np.ndarray, float]:
    """Use cv2.minAreaRect() to straighten angled/3D packaging text regions."""
    h_img, w_img = bgr_image.shape[:2]
    rect = cv2.minAreaRect(contour)
    (cx, cy), (rw, rh), angle = rect
    if rw < rh:
        rw, rh = rh, rw
        angle += 90.0
    if angle > 45.0:
        angle -= 90.0
    if angle < -45.0:
        angle += 90.0

    # Only warp if slant is noticeable (> 2 degrees) and within reasonable tilt (< 35 degrees)
    if abs(angle) < 2.0 or abs(angle) > 35.0:
        x, y, cw, ch = cv2.boundingRect(contour)
        return crop_region(bgr_image, {"x": x, "y": y, "w": cw, "h": ch}, pad=pad), 0.0

    M = cv2.getRotationMatrix2D((cx, cy), angle, 1.0)
    warped = cv2.warpAffine(bgr_image, M, (w_img, h_img), flags=cv2.INTER_CUBIC, borderValue=(255, 255, 255))
    x0 = max(0, int(cx - rw / 2.0) - pad - 12)
    y0 = max(0, int(cy - rh / 2.0) - pad - 8)
    x1 = min(w_img, int(cx + rw / 2.0) + pad + 12)
    y1 = min(h_img, int(cy + rh / 2.0) + pad + 8)
    if x1 <= x0 or y1 <= y0:
        x, y, cw, ch = cv2.boundingRect(contour)
        return crop_region(bgr_image, {"x": x, "y": y, "w": cw, "h": ch}, pad=pad), 0.0
    return warped[y0:y1, x0:x1].copy(), round(float(angle), 1)


def detect_prominent_text_regions(resized_bgr: np.ndarray, max_regions: int = 6) -> tuple[np.ndarray, list[dict]]:
    """Detect visually prominent product-name text blocks anywhere in the image.

    Uses larger-scale Black-Hat (bold dark-on-light titles) and Top-Hat (bold light-on-dark
    titles), filters out barcode-like regions, and computes minAreaRect deskew crops for
    angled/3D packaging faces.
    """
    h_img, w_img = resized_bgr.shape[:2]
    gray = to_grayscale(resized_bgr)
    s = max(0.6, w_img / 1400.0)

    hat_k = cv2.getStructuringElement(cv2.MORPH_RECT, (max(15, int(35 * s)), max(7, int(15 * s))))
    close_k = cv2.getStructuringElement(cv2.MORPH_RECT, (max(21, int(45 * s)), max(7, int(15 * s))))

    raw_candidates = []
    for polarity, op in (("dark_on_light", cv2.MORPH_BLACKHAT), ("light_on_dark", cv2.MORPH_TOPHAT)):
        feat = cv2.morphologyEx(gray, op, hat_k)
        _, bw = cv2.threshold(feat, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        conn = cv2.morphologyEx(bw, cv2.MORPH_CLOSE, close_k)
        contours, _ = cv2.findContours(conn, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        min_w = max(80, int(110 * s))
        min_h = max(28, int(36 * s))
        max_area = int(w_img * h_img * 0.55)

        for cnt in contours:
            x, y, cw, ch = cv2.boundingRect(cnt)
            area = cw * ch
            if cw < min_w or ch < min_h or area > max_area:
                continue
            if _is_barcode_like(gray[y:y + ch, x:x + cw]):
                continue
            # Prominence score favors taller/wider text bands with reasonable horizontal aspect
            aspect = cw / float(max(1, ch))
            if aspect < 0.8 or aspect > 14.0:
                continue
            prominence = (ch * 2.0) + (cw * 0.4)
            deskew_crop, angle = _deskew_contour_crop(resized_bgr, cnt, pad=18)
            raw_candidates.append({
                "x": int(x), "y": int(y), "w": int(cw), "h": int(ch),
                "area": int(area),
                "polarity": polarity,
                "angle": angle,
                "prominence": round(prominence, 1),
                "crop": crop_region(resized_bgr, {"x": x, "y": y, "w": cw, "h": ch}, pad=18),
                "deskew_crop": deskew_crop,
            })

    # Deduplicate heavily overlapping boxes (keep higher prominence)
    raw_candidates.sort(key=lambda r: r["prominence"], reverse=True)
    selected = []
    for cand in raw_candidates:
        dup = False
        for keep in selected:
            ix1, iy1 = max(cand["x"], keep["x"]), max(cand["y"], keep["y"])
            ix2 = min(cand["x"] + cand["w"], keep["x"] + keep["w"])
            iy2 = min(cand["y"] + cand["h"], keep["y"] + keep["h"])
            inter = max(0, ix2 - ix1) * max(0, iy2 - iy1)
            smaller = min(cand["area"], keep["area"])
            if smaller > 0 and (inter / float(smaller)) > 0.70 and cand["polarity"] == keep["polarity"]:
                dup = True
                break
        if not dup:
            selected.append(cand)
        if len(selected) >= max_regions:
            break

    overlay = resized_bgr.copy()
    for idx, r in enumerate(selected, start=1):
        color = (180, 60, 220) if r["polarity"] == "dark_on_light" else (0, 140, 255)
        cv2.rectangle(overlay, (r["x"], r["y"]), (r["x"] + r["w"], r["y"] + r["h"]), color, 3)
        lbl = f"P{idx}" + (f" ({r['angle']:+.0f}d)" if abs(r["angle"]) >= 2.0 else "")
        cv2.putText(
            overlay, lbl, (r["x"] + 4, max(22, r["y"] - 6)),
            cv2.FONT_HERSHEY_SIMPLEX, 0.65, color, 2, cv2.LINE_AA,
        )

    return overlay, selected


def _ocr_with_boxes(img: np.ndarray, psm: int) -> dict:
    """Run image_to_data() (ignoring -1 confidences) and image_to_string() fallback."""
    cfg = f"--oem 3 --psm {psm}"
    data = pytesseract.image_to_data(img, config=cfg, output_type=Output.DICT)
    words = []
    lines_map: dict[tuple[int, int, int], list[str]] = {}
    valid_confs = []

    n = len(data.get("text", []))
    for i in range(n):
        txt = (data["text"][i] or "").strip()
        if not txt:
            continue
        try:
            conf = float(data["conf"][i])
        except (TypeError, ValueError):
            conf = -1.0
        words.append({
            "text": txt,
            "conf": round(conf, 2) if conf >= 0 else None,
            "left": int(data["left"][i]),
            "top": int(data["top"][i]),
            "width": int(data["width"][i]),
            "height": int(data["height"][i]),
        })
        if conf >= 0:
            valid_confs.append(conf)
        key = (int(data["block_num"][i]), int(data["par_num"][i]), int(data["line_num"][i]))
        lines_map.setdefault(key, []).append(txt)

    raw_text = "\n".join(" ".join(toks) for _, toks in sorted(lines_map.items()))
    if not raw_text.strip():
        raw_text = (pytesseract.image_to_string(img, config=cfg) or "").strip()
    avg_conf = round(sum(valid_confs) / len(valid_confs), 2) if valid_confs else None
    return {"raw_text": raw_text, "words": words, "average_confidence": avg_conf}


def parse_medicine_name_from_text(raw_text: str, words: list[dict] | None = None) -> dict:
    """Parse product name, variant, strength, and dosage form from candidate OCR text.

    Distinguishes core brand name (e.g. 'Excedrin') from variant ('Extra Strength'),
    strength ('500mg'), dosage form ('Caplet'), and marketing/legal/LOT/EXP lines.
    """
    lines = [ln.strip() for ln in (raw_text or "").splitlines() if ln.strip()]
    full_text = "\n".join(lines)

    strength_m = _STRENGTH_RE.search(full_text)
    dosage_m = _DOSAGE_FORM_RE.search(full_text)
    variant_m = _VARIANT_RE.search(full_text)

    strength = strength_m.group(1).strip() if strength_m else None
    dosage_form = dosage_m.group(1).rstrip("sS").title() if dosage_m else None
    product_variant = variant_m.group(1).strip().title() if variant_m else None

    # Build a lookup of word heights and confidences from image_to_data()
    word_stats: dict[str, list[tuple[int, float]]] = {}
    for w in (words or []):
        clean_w = re.sub(r"[^A-Za-z0-9]", "", w.get("text") or "").upper()
        if len(clean_w) >= 3:
            word_stats.setdefault(clean_w, []).append((int(w.get("height", 0)), float(w["conf"]) if w.get("conf") is not None else 0.0))

    best_name = None
    best_score = -1.0
    best_conf = None
    rejection_reasons = []

    for line in lines:
        if _NON_MEDICINE_RE.search(line):
            # Still inspect if a bold brand token sits alongside a dosage word like "AUGMENTIN 625mg Tablets"
            stripped = _STRENGTH_RE.sub("", line)
            stripped = _DOSAGE_FORM_RE.sub("", stripped)
            stripped = _PACK_COUNT_RE.sub("", stripped)
            if _NON_MEDICINE_RE.search(stripped):
                rejection_reasons.append(f"Rejected '{line[:40]}': contains batch/expiry/manufacturer/boilerplate keyword")
                continue
        else:
            stripped = _STRENGTH_RE.sub("", line)
            stripped = _DOSAGE_FORM_RE.sub("", stripped)
            stripped = _PACK_COUNT_RE.sub("", stripped)

        # Remove variant phrase from core brand name candidate (preserve variant separately)
        core = _VARIANT_RE.sub("", stripped)
        core = re.sub(r"[^A-Za-z0-9\s\-+]", " ", core)
        core = re.sub(r"\s+", " ", core).strip(" -+")

        # Keep meaningful alphabetic words (drop stray 1-2 char OCR noise like 'i', 'N', 'Ny', 'tt')
        tokens = [t for t in core.split() if len(t) >= 2 and sum(c.isalpha() for c in t) >= 2]
        # Filter out pure stopwords / generic descriptors
        brand_tokens = [t for t in tokens if t.upper() not in _STOP_ONLY_WORDS and not t.isdigit()]
        # Require at least one token with >= 4 letters (or >= 3 if all-caps clean brand token like "Zyr")
        long_tokens = [t for t in brand_tokens if len(t) >= 4 and t.isalpha()]
        if not long_tokens:
            if core:
                rejection_reasons.append(f"Rejected '{core[:35]}': too short or generic/variant-only")
            continue

        # Keep up to 3 leading meaningful brand tokens (e.g., "Excedrin", "Surbex Z", "Panadol")
        kept = []
        for t in tokens:
            if t.upper() in _STOP_ONLY_WORDS:
                continue
            if len(t) >= 4 and t.isalpha():
                kept.append(t)
            elif kept and len(t) <= 3 and t.isalpha():
                kept.append(t)
            if len(kept) >= 3:
                break

        candidate = " ".join(kept).strip()
        if not candidate:
            continue

        # Score candidate by: word length, uppercase brand prominence, bounding-box height, and confidence
        heights = []
        confs = []
        for t in kept:
            stats = word_stats.get(t.upper(), [])
            for h_px, c_val in stats:
                heights.append(h_px)
                if c_val > 0:
                    confs.append(c_val)

        avg_h = (sum(heights) / len(heights)) if heights else 24.0
        avg_c = (sum(confs) / len(confs)) if confs else 50.0
        # Penalize heavily mixed-case gibberish or excessive vowels/consonant runs
        alpha_ratio = sum(c.isalpha() for c in candidate) / float(max(1, len(candidate.replace(" ", ""))))
        if alpha_ratio < 0.8:
            rejection_reasons.append(f"Rejected '{candidate}': low alphabetic ratio")
            continue

        # Favor clean 5-16 char brand names with strong visual height & confidence
        # Penalize very short 4-char fragments (like "Stre" or "Sara") relative to full brand names
        main_len = len(long_tokens[0])
        len_bonus = min(38.0, main_len * 4.5) if main_len >= 5 else 8.0
        height_bonus = min(35.0, avg_h * 0.6)
        conf_bonus = avg_c * 0.35
        upper_bonus = 12.0 if kept[0].isupper() else 0.0
        score = round(len_bonus + height_bonus + conf_bonus + upper_bonus, 2)

        if score > best_score:
            best_score = score
            best_name = candidate.title() if candidate.isupper() else candidate
            best_conf = round(avg_c, 1) if confs else None

    full_product = best_name
    if best_name and product_variant and product_variant.lower() not in best_name.lower():
        full_product = f"{best_name} {product_variant}"

    return {
        "medicine_name": best_name,
        "product_variant": product_variant,
        "full_product_name": full_product,
        "strength": strength,
        "dosage_form": dosage_form,
        "score": round(best_score, 2) if best_name else 0.0,
        "confidence": best_conf,
        "rejection_reasons": rejection_reasons[:6],
    }


def suggest_catalogue_matches(candidate_name: str | None, known_medicines: list[dict] | None, min_score: float = 55.0) -> list[dict]:
    """Case-insensitive fuzzy matching against existing Medicine catalogue records.

    Suggestions are advisory only — never silently overwrite OCR text without user confirmation.
    """
    if not candidate_name or not known_medicines:
        return []
    cand_norm = candidate_name.strip().lower()
    suggestions = []
    for m in known_medicines:
        mname = (m.get("MedicineName") or "").strip()
        if not mname:
            continue
        m_norm = mname.lower()
        ratio = SequenceMatcher(None, cand_norm, m_norm).ratio() * 100.0
        # Also compare against first word (e.g. "Panadol" vs "Panadol Extra")
        first_ratio = SequenceMatcher(None, cand_norm.split()[0], m_norm.split()[0]).ratio() * 100.0
        score = round(max(ratio, first_ratio * 0.92), 1)
        if score >= min_score:
            suggestions.append({
                "medicine_id": m["MedicineID"],
                "medicine_name": mname,
                "strength": m.get("Strength"),
                "dosage_form": m.get("DosageForm"),
                "match_score": score,
            })
    suggestions.sort(key=lambda s: s["match_score"], reverse=True)
    return suggestions[:3]


def extract_medicine_name(
    image_path: str | Path,
    processed_dir: Path | None = None,
    known_medicines: list[dict] | None = None,
    manual_crop_box: dict | None = None,
) -> dict:
    """Dedicated, independent Medicine Name extraction pipeline.

    Runs on the full original image, enhanced full-image variants, and prominent
    (including minAreaRect-deskewed) product-name text regions across multiple PSMs.
    """
    cmd = resolve_tesseract_cmd()
    if not cmd:
        return {
            "status": "unavailable",
            "error": "Tesseract OCR is not installed.",
            "medicine_name": None,
            "product_variant": None,
            "full_product_name": None,
            "strength": None,
            "dosage_form": None,
            "confidence": None,
            "needs_verification": True,
            "roi_filename": None,
            "prominent_overlay_filename": None,
            "sharpened_filename": None,
            "candidate_crops": [],
            "candidates": [],
            "catalogue_suggestions": [],
            "selection_reason": "Tesseract OCR unavailable.",
        }

    pytesseract.pytesseract.tesseract_cmd = cmd
    orig_path = Path(image_path)
    out_dir = Path(processed_dir) if processed_dir else Path(Config.UPLOAD_PROCESSED_DIR)
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = orig_path.stem

    bgr = load_cv_image(orig_path)
    variants = generate_medicine_name_full_variants(bgr)
    resized = variants["resized"]
    res_h, res_w = resized.shape[:2]

    sharpened_filename = f"{stem}_sharpened.png"
    save_cv_image(variants["sharpened"], out_dir / sharpened_filename)

    candidate_crops = []
    evaluations = []
    roi_med_name_filename = None
    prominent_overlay_filename = None

    if manual_crop_box:
        bx = int(max(0.0, min(1.0, float(manual_crop_box["x"]))) * res_w)
        by = int(max(0.0, min(1.0, float(manual_crop_box["y"]))) * res_h)
        bw = int(max(0.02, min(1.0, float(manual_crop_box["w"]))) * res_w)
        bh = int(max(0.02, min(1.0, float(manual_crop_box["h"]))) * res_h)
        crop = crop_region(resized, {"x": bx, "y": by, "w": bw, "h": bh}, pad=12)
        roi_med_name_filename = f"{stem}_roi_med_name.png"
        save_cv_image(crop, out_dir / roi_med_name_filename)
        candidate_crops.append({"label": "Manual Medicine-Name Crop", "filename": roi_med_name_filename})

        cg = to_grayscale(crop)
        up = cv2.resize(cg, None, fx=2.0, fy=2.0, interpolation=cv2.INTER_CUBIC) if crop.shape[1] < 600 else cg
        clahe_c = enhance_contrast(up, method="clahe")
        inv_c = cv2.bitwise_not(clahe_c)
        for v_label, v_img in (("manual_orig", crop), ("manual_clahe", clahe_c), ("manual_inverted", inv_c)):
            for psm in (6, 7, 11):
                ocr = _ocr_with_boxes(v_img, psm=psm)
                parsed = parse_medicine_name_from_text(ocr["raw_text"], ocr["words"])
                evaluations.append({
                    "source": "Manual Crop",
                    "variant": v_label,
                    "psm": psm,
                    "crop_filename": roi_med_name_filename,
                    "raw_text": ocr["raw_text"],
                    "avg_confidence": ocr["average_confidence"],
                    "parsed": parsed,
                    "score": parsed["score"],
                })
    else:
        # 1. Detect prominent product-name text regions (with automatic deskewing)
        overlay, prom_regions = detect_prominent_text_regions(resized, max_regions=5)
        prominent_overlay_filename = f"{stem}_prominent_regions.png"
        save_cv_image(overlay, out_dir / prominent_overlay_filename)

        for idx, r in enumerate(prom_regions, start=1):
            fname = f"{stem}_name_crop_{idx}.png"
            # Save the deskewed crop when angled so staff see the straightened title
            best_crop_img = r["deskew_crop"] if abs(r["angle"]) >= 2.0 else r["crop"]
            save_cv_image(best_crop_img, out_dir / fname)
            candidate_crops.append({
                "label": f"P{idx} ({r['polarity']}, angle {r['angle']:+.1f}°)",
                "filename": fname,
                "angle": r["angle"],
                "prominence": r["prominence"],
            })

            cg = to_grayscale(best_crop_img)
            clahe_c = enhance_contrast(cg, method="clahe")
            sharp_c = cv2.addWeighted(clahe_c, 1.5, cv2.GaussianBlur(clahe_c, (0, 0), 1.5), -0.5, 0)
            ocr_inputs = [("deskew_gray" if abs(r["angle"]) >= 2.0 else "crop_gray", cg), ("crop_sharpened", sharp_c)]
            if r["polarity"] == "light_on_dark":
                ocr_inputs.append(("crop_inverted", cv2.bitwise_not(clahe_c)))

            for v_label, v_img in ocr_inputs:
                for psm in (6, 7):
                    ocr = _ocr_with_boxes(v_img, psm=psm)
                    parsed = parse_medicine_name_from_text(ocr["raw_text"], ocr["words"])
                    # Small prominence bonus for larger/straightened front-of-box title regions
                    bonus = 8.0 if parsed["medicine_name"] and abs(r["angle"]) >= 2.0 else (4.0 if parsed["medicine_name"] else 0.0)
                    evaluations.append({
                        "source": f"Prominent P{idx}",
                        "variant": v_label,
                        "psm": psm,
                        "crop_filename": fname,
                        "raw_text": ocr["raw_text"],
                        "avg_confidence": ocr["average_confidence"],
                        "parsed": parsed,
                        "score": round(parsed["score"] + bonus, 2),
                    })

        # 2. Full-image passes (original resized, CLAHE, sharpened, Otsu) across PSM 3, 6, 11, 12
        full_passes = [
            ("resized_orig", variants["resized"], 11),
            ("full_clahe", variants["clahe"], 6),
            ("full_clahe", variants["clahe"], 11),
            ("full_sharpened", variants["sharpened"], 12),
            ("full_otsu", variants["otsu_thresh"], 3),
        ]
        for v_label, v_img, psm in full_passes:
            ocr = _ocr_with_boxes(v_img, psm=psm)
            parsed = parse_medicine_name_from_text(ocr["raw_text"], ocr["words"])
            evaluations.append({
                "source": "Full Image",
                "variant": v_label,
                "psm": psm,
                "crop_filename": None,
                "raw_text": ocr["raw_text"],
                "avg_confidence": ocr["average_confidence"],
                "parsed": parsed,
                "score": parsed["score"],
            })

    # Rank all candidates by medicine-name relevance score, then confidence
    evaluations.sort(key=lambda e: (e["score"], e["avg_confidence"] or 0.0), reverse=True)
    winner = next((e for e in evaluations if e["parsed"].get("medicine_name")), None)

    # Also check if any pass recognized a Product Variant (e.g., "Extra Strength") even on another line/crop
    detected_variant = winner["parsed"].get("product_variant") if winner else None
    if not detected_variant:
        for e in evaluations:
            if e["parsed"].get("product_variant"):
                detected_variant = e["parsed"]["product_variant"]
                break

    detected_strength = winner["parsed"].get("strength") if winner else None
    detected_dosage = winner["parsed"].get("dosage_form") if winner else None

    if winner:
        med_name = winner["parsed"]["medicine_name"]
        full_name = med_name
        if detected_variant and detected_variant.lower() not in med_name.lower():
            full_name = f"{med_name} {detected_variant}"
        med_conf = winner["parsed"].get("confidence") or winner["avg_confidence"]
        if winner.get("crop_filename") and (out_dir / winner["crop_filename"]).is_file():
            roi_med_name_filename = f"{stem}_roi_med_name.png"
            # Copy winning crop to dedicated _roi_med_name.png
            (out_dir / roi_med_name_filename).write_bytes((out_dir / winner["crop_filename"]).read_bytes())
        selection_reason = (
            f"Selected '{med_name}' from {winner['source']} ({winner['variant']}, PSM {winner['psm']}) "
            f"with relevance score {winner['score']} and confidence {med_conf or 'N/A'}%."
        )
    else:
        med_name = None
        full_name = None
        med_conf = None
        selection_reason = "No reliable medicine-name candidate passed relevance and noise filtering."

    # Annotate every candidate with an explicit Selected / Rejected explanation for the Debug page
    debug_candidates = []
    for idx, e in enumerate(evaluations[:20]):
        p = e["parsed"]
        is_selected = winner is not None and e is winner
        if is_selected:
            reason = f"SELECTED: highest relevance score ({e['score']})"
        elif not p.get("medicine_name"):
            reason = "; ".join(p["rejection_reasons"][:2]) if p.get("rejection_reasons") else "Rejected: no valid brand token found"
        else:
            reason = f"Rejected: lower relevance score ({e['score']} vs winner {winner['score'] if winner else 0})"
        debug_candidates.append({
            "source": e["source"],
            "variant": e["variant"],
            "psm": e["psm"],
            "candidate_name": p.get("medicine_name"),
            "variant_text": p.get("product_variant"),
            "score": e["score"],
            "confidence": p.get("confidence") or e["avg_confidence"],
            "selected": is_selected,
            "reason": reason,
            "raw_text": (e["raw_text"] or "").replace("\n", " | ")[:100],
        })

    suggestions = suggest_catalogue_matches(full_name or med_name, known_medicines)

    debug_payload = {
        "medicine_name": med_name,
        "product_variant": detected_variant,
        "full_product_name": full_name,
        "strength": detected_strength,
        "dosage_form": detected_dosage,
        "confidence": med_conf,
        "selection_reason": selection_reason,
        "roi_filename": roi_med_name_filename,
        "prominent_overlay_filename": prominent_overlay_filename,
        "sharpened_filename": sharpened_filename,
        "candidate_crops": candidate_crops,
        "candidates": debug_candidates,
        "catalogue_suggestions": suggestions,
    }
    (out_dir / f"{stem}_med_name_debug.json").write_text(json.dumps(debug_payload, indent=2), encoding="utf-8")

    return {
        "status": "completed",
        "error": None,
        "needs_verification": True,
        **debug_payload,
    }
