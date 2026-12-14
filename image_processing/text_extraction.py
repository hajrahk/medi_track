"""Multi-pass, multi-variant ROI Tesseract OCR engine with relevance scoring and debug telemetry."""
import json
import os
from pathlib import Path
import re
import shutil

import cv2
import numpy as np
import pytesseract
from pytesseract import Output

from config import Config
from image_processing.image_loader import load_cv_image, save_cv_image
from image_processing.preprocessing import generate_roi_variants, resize_image
from image_processing.segmentation import crop_region, propose_text_regions
from image_processing.text_parser import parse_ocr_text, score_parsed_result

_LABEL_HINT_RE = re.compile(r"\b(?:LOT|BATCH|B\.?\s*NO|EXP|EXPIRY|USE\s*BEFORE|MFG|MFD)\b", re.IGNORECASE)


def resolve_tesseract_cmd() -> str | None:
    """Return a runnable Tesseract executable path if installed, else None."""
    candidates = [
        Config.TESSERACT_CMD,
        r"C:\Program Files\Tesseract-OCR\tesseract.exe",
        r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
        os.path.join(os.getenv("LOCALAPPDATA", ""), "Programs", "Tesseract-OCR", "tesseract.exe"),
        shutil.which("tesseract"),
    ]
    for c in candidates:
        if c and Path(c).is_file():
            return str(c)
    return None


def is_tesseract_available() -> bool:
    return resolve_tesseract_cmd() is not None


def _run_tesseract_pass(img: np.ndarray, psm: int = 6) -> dict:
    """Run image_to_data() (and image_to_string() fallback) on a single image & PSM.

    Ignores invalid confidence values (< 0, e.g. -1) when computing average confidence.
    """
    config_str = f"--oem 3 --psm {psm}"
    data = pytesseract.image_to_data(img, config=config_str, output_type=Output.DICT)

    words = []
    lines_map: dict[tuple[int, int, int], list[str]] = {}
    valid_confs = []

    n = len(data.get("text", []))
    for i in range(n):
        word = (data["text"][i] or "").strip()
        if not word:
            continue
        try:
            conf = float(data["conf"][i])
        except (TypeError, ValueError):
            conf = -1.0

        words.append({
            "text": word,
            "conf": round(conf, 2) if conf >= 0 else None,
            "left": int(data["left"][i]),
            "top": int(data["top"][i]),
            "width": int(data["width"][i]),
            "height": int(data["height"][i]),
        })
        if conf >= 0:
            valid_confs.append(conf)

        key = (int(data["block_num"][i]), int(data["par_num"][i]), int(data["line_num"][i]))
        lines_map.setdefault(key, []).append(word)

    raw_text = "\n".join(" ".join(tokens) for _, tokens in sorted(lines_map.items()))
    if not raw_text.strip():
        raw_text = (pytesseract.image_to_string(img, config=config_str) or "").strip()

    avg_conf = round(sum(valid_confs) / len(valid_confs), 2) if valid_confs else None
    return {
        "raw_text": raw_text,
        "words": words,
        "average_confidence": avg_conf,
    }


def extract_text_from_image(
    image_path: str | Path,
    psm: int = 6,
    extra_image_paths: list[str | Path] | None = None,
    include_inverted: bool = False,
) -> dict:
    """Simple single/multi-image OCR helper (retained for direct calls and unit tests)."""
    cmd = resolve_tesseract_cmd()
    if not cmd:
        return {
            "status": "unavailable",
            "error": "Tesseract OCR is not installed. Install Tesseract to enable automatic text extraction.",
            "raw_text": "",
            "words": [],
            "average_confidence": None,
        }

    pytesseract.pytesseract.tesseract_cmd = cmd
    primary_img = load_cv_image(image_path)
    first = _run_tesseract_pass(primary_img, psm=psm)

    seen_lines = {ln.strip().upper() for ln in first["raw_text"].splitlines() if ln.strip()}
    merged_lines = [ln for ln in first["raw_text"].splitlines() if ln.strip()]
    all_words = list(first["words"])
    confs = [w["conf"] for w in first["words"] if w["conf"] is not None]

    extra_imgs = []
    if extra_image_paths:
        for p in extra_image_paths:
            if p and Path(p).is_file():
                extra_imgs.append(load_cv_image(p))
    if include_inverted:
        base_for_inv = extra_imgs[0] if extra_imgs else primary_img
        extra_imgs.append(cv2.bitwise_not(base_for_inv))

    for extra in extra_imgs:
        res = _run_tesseract_pass(extra, psm=11)
        for ln in res["raw_text"].splitlines():
            clean = ln.strip()
            if clean and clean.upper() not in seen_lines:
                seen_lines.add(clean.upper())
                merged_lines.append(clean)
        all_words.extend(res["words"])
        confs.extend(w["conf"] for w in res["words"] if w["conf"] is not None)

    avg_conf = round(sum(confs) / len(confs), 2) if confs else None
    return {
        "status": "completed",
        "error": None,
        "raw_text": "\n".join(merged_lines),
        "words": all_words,
        "average_confidence": avg_conf,
    }


def _evaluate_crop_variants(
    crop_bgr: np.ndarray,
    region_label: str,
    prefer_inverted: bool,
    known_medicine_names: list[str] | None,
    psms: tuple[int, ...] = (6, 11),
) -> list[dict]:
    """Run all 7 preprocessing variants on a cropped ROI across selected PSMs and score each."""
    variants = generate_roi_variants(crop_bgr, prefer_inverted=prefer_inverted)
    runs = []

    # Fast primary PSM on all 7 variants, plus secondary PSM on the highest-yield variants
    for v_name, v_img in variants.items():
        v_psms = psms if v_name in ("clahe", "inverted_gray", "otsu_thresh", "morphological") else (psms[0],)
        for psm in v_psms:
            res = _run_tesseract_pass(v_img, psm=psm)
            parsed = parse_ocr_text(
                res["raw_text"],
                known_medicine_names=known_medicine_names,
                words=res["words"],
            )
            rel_score = score_parsed_result(parsed)
            if _LABEL_HINT_RE.search(res["raw_text"]):
                rel_score += 10
            runs.append({
                "region": region_label,
                "variant": v_name,
                "psm": psm,
                "raw_text": res["raw_text"],
                "average_confidence": res["average_confidence"],
                "relevance_score": rel_score,
                "words": res["words"],
                "parsed": parsed,
            })

    # If the crop is very short (single line), also test PSM 7 (single line) & PSM 13 (raw line)
    h, w = crop_bgr.shape[:2]
    if h > 0 and (w / float(h)) > 3.2:
        best_base = variants["inverted_gray"] if prefer_inverted else variants["clahe"]
        for psm in (7, 13):
            res = _run_tesseract_pass(best_base, psm=psm)
            parsed = parse_ocr_text(res["raw_text"], known_medicine_names=known_medicine_names, words=res["words"])
            rel_score = score_parsed_result(parsed) + (10 if _LABEL_HINT_RE.search(res["raw_text"]) else 0)
            runs.append({
                "region": region_label,
                "variant": "inverted_gray" if prefer_inverted else "clahe",
                "psm": psm,
                "raw_text": res["raw_text"],
                "average_confidence": res["average_confidence"],
                "relevance_score": rel_score,
                "words": res["words"],
                "parsed": parsed,
            })

    return runs


def run_multi_pass_ocr(
    original_path: str | Path,
    processed_dir: Path | None = None,
    known_medicine_names: list[str] | None = None,
    manual_crop_box: dict | None = None,
) -> dict:
    """Full region-aware, 7-variant, multi-PSM OCR pipeline with debug telemetry.

    1. Resizes image preserving aspect ratio.
    2. Detects candidate text regions via Top-Hat & Black-Hat morphology (or uses manual crop).
    3. Screens regions to identify LOT/BATCH/EXP/MFG regions and prominent brand-name regions.
    4. Runs all 7 preprocessing variants on the best candidate ROIs and compares by field relevance.
    5. Merges the best structured fields across variants (e.g., best LOT from otsu_inv + best EXP from clahe).
    6. Saves the cropped LOT/EXP region and debug JSON for the Verification & Debug UIs.
    """
    cmd = resolve_tesseract_cmd()
    if not cmd:
        return {
            "status": "unavailable",
            "error": "Tesseract OCR is not installed. Install Tesseract to enable automatic text extraction.",
            "raw_text": "",
            "words": [],
            "average_confidence": None,
            "parsed": parse_ocr_text(""),
            "roi_filename": None,
            "cropped_regions": [],
            "variant_runs": [],
            "best_variant": None,
            "best_psm": None,
        }

    pytesseract.pytesseract.tesseract_cmd = cmd
    orig_path = Path(original_path)
    out_dir = Path(processed_dir) if processed_dir else Path(Config.UPLOAD_PROCESSED_DIR)
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = orig_path.stem

    bgr = load_cv_image(orig_path)
    resized = resize_image(bgr)
    res_h, res_w = resized.shape[:2]

    cropped_regions = []
    all_runs: list[dict] = []
    prominent_lines: list[str] = []
    roi_lot_exp_filename = None

    if manual_crop_box:
        # User drew a crop box in normalized [0..1] coordinates on the Original Image
        bx = int(max(0.0, min(1.0, float(manual_crop_box["x"]))) * res_w)
        by = int(max(0.0, min(1.0, float(manual_crop_box["y"]))) * res_h)
        bw = int(max(0.02, min(1.0, float(manual_crop_box["w"]))) * res_w)
        bh = int(max(0.02, min(1.0, float(manual_crop_box["h"]))) * res_h)
        crop = crop_region(resized, {"x": bx, "y": by, "w": bw, "h": bh}, pad=10)
        roi_lot_exp_filename = f"{stem}_roi_lot_exp.png"
        save_cv_image(crop, out_dir / roi_lot_exp_filename)
        cropped_regions.append({"label": "Manual Crop", "filename": roi_lot_exp_filename, "polarity": "manual"})

        # Test both normal and inverted polarities on a manual crop
        mean_val = float(np.mean(cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)))
        prefer_inv = mean_val < 135.0
        all_runs.extend(_evaluate_crop_variants(crop, "Manual Crop", prefer_inv, known_medicine_names, psms=(6, 11)))
    else:
        # Automatic region proposals (Top-Hat light-on-dark + Black-Hat dark-on-light)
        _, regions = propose_text_regions(resized, max_regions=10)

        # Quick screening pass on each proposed ROI to find label-bearing and prominent brand ROIs
        screened = []
        for idx, r in enumerate(regions, start=1):
            crop = crop_region(resized, r, pad=16)
            cg = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
            up = cv2.resize(cg, None, fx=2.0, fy=2.0, interpolation=cv2.INTER_CUBIC)
            prefer_inv = r["polarity"] == "light_on_dark"
            screen_img = cv2.bitwise_not(up) if prefer_inv else up
            quick = _run_tesseract_pass(screen_img, psm=6)
            q_parsed = parse_ocr_text(quick["raw_text"], known_medicine_names=known_medicine_names, words=quick["words"])
            q_score = score_parsed_result(q_parsed)
            has_label = bool(_LABEL_HINT_RE.search(quick["raw_text"]))
            if has_label:
                q_score += 20

            fname = f"{stem}_roi_{idx}.png"
            save_cv_image(crop, out_dir / fname)
            info = {
                "index": idx,
                "label": f"R{idx} ({r['polarity']})",
                "filename": fname,
                "polarity": r["polarity"],
                "box": r,
                "crop": crop,
                "quick_text": quick["raw_text"],
                "quick_score": q_score,
                "has_label": has_label,
                "prefer_inv": prefer_inv,
            }
            screened.append(info)
            cropped_regions.append({
                "label": info["label"],
                "filename": fname,
                "polarity": r["polarity"],
                "quick_text": quick["raw_text"],
            })

            # Collect prominent brand-name candidate lines from larger dark-on-light or top regions
            if r["w"] >= int(res_w * 0.20) and quick["raw_text"].strip():
                for ln in quick["raw_text"].splitlines():
                    if ln.strip():
                        prominent_lines.append(ln.strip())

        # Deep 7-variant OCR on top label-bearing ROIs (up to 3) + top prominent ROI
        screened.sort(key=lambda s: (s["has_label"], s["quick_score"], s["box"]["area"]), reverse=True)
        selected_rois = screened[:3]

        for roi in selected_rois:
            runs = _evaluate_crop_variants(
                roi["crop"], roi["label"], roi["prefer_inv"], known_medicine_names, psms=(6, 11)
            )
            all_runs.extend(runs)

        # Also run a clean full-image CLAHE + inverted pass as safety net for clean flat labels
        full_variants = generate_roi_variants(resized, prefer_inverted=False)
        for v_name in ("clahe", "otsu_thresh", "inverted_gray"):
            res = _run_tesseract_pass(full_variants[v_name], psm=6)
            parsed = parse_ocr_text(res["raw_text"], known_medicine_names=known_medicine_names, words=res["words"])
            rel_score = score_parsed_result(parsed) + (10 if _LABEL_HINT_RE.search(res["raw_text"]) else 0)
            all_runs.append({
                "region": "Full Image",
                "variant": v_name,
                "psm": 6,
                "raw_text": res["raw_text"],
                "average_confidence": res["average_confidence"],
                "relevance_score": rel_score,
                "words": res["words"],
                "parsed": parsed,
            })

        # Pick the best LOT/EXP ROI crop to display on the Verification page
        best_label_roi = next((r for r in screened if r["has_label"]), None)
        if not best_label_roi and selected_rois:
            best_label_roi = selected_rois[0]
        if best_label_roi:
            roi_lot_exp_filename = f"{stem}_roi_lot_exp.png"
            save_cv_image(best_label_roi["crop"], out_dir / roi_lot_exp_filename)

    # Sort all runs by relevance score first, then average confidence
    all_runs.sort(key=lambda r: (r["relevance_score"], r["average_confidence"] or 0.0), reverse=True)
    best_run = all_runs[0] if all_runs else None

    # Merge best field evidence across top-scoring runs (e.g., if CLAHE read EXP MAY24 cleanly
    # and Otsu Inverted read LOT HL4V cleanly, combine them without inventing anything!)
    merged_lines = []
    seen = set()
    merged_words = []
    for r in all_runs[:6]:
        if r["relevance_score"] <= 0 and len(merged_lines) >= 6:
            continue
        for ln in r["raw_text"].splitlines():
            clean = ln.strip()
            if clean and clean.upper() not in seen:
                seen.add(clean.upper())
                merged_lines.append(clean)
        merged_words.extend(r["words"])

    # Build final parsed result prioritizing best-scoring run for each field
    final_raw_text = "\n".join(merged_lines)
    final_parsed = parse_ocr_text(
        final_raw_text,
        known_medicine_names=known_medicine_names,
        words=merged_words,
        prominent_lines=prominent_lines,
    )

    # Prefer exact highest-scoring variant's parsed EXP / BATCH / MFG when available
    for field_key, iso_key, raw_key, meta_key in (
        ("expiry_date", "expiry_date_iso", "expiry_date_raw", "expiry_date_meta"),
        ("manufacturing_date", "manufacturing_date_iso", "manufacturing_date_raw", "manufacturing_date_meta"),
    ):
        best_for_date = next(
            (r for r in all_runs if r["parsed"].get(iso_key) and not (r["parsed"].get(meta_key) or {}).get("ocr_corrected")),
            None,
        ) or next((r for r in all_runs if r["parsed"].get(iso_key)), None)
        if best_for_date:
            p = best_for_date["parsed"]
            final_parsed[field_key] = p[field_key]
            final_parsed[iso_key] = p[iso_key]
            final_parsed[raw_key] = p[raw_key]
            final_parsed[meta_key] = p[meta_key]
            if field_key in final_parsed["missing_fields"]:
                final_parsed["missing_fields"].remove(field_key)
            if p["field_confidences"].get(field_key) is not None:
                final_parsed["field_confidences"][field_key] = p["field_confidences"][field_key]

    best_for_batch = next((r for r in all_runs if r["parsed"].get("batch_number")), None)
    if best_for_batch:
        p = best_for_batch["parsed"]
        final_parsed["batch_number"] = p["batch_number"]
        if "batch_number" in final_parsed["missing_fields"]:
            final_parsed["missing_fields"].remove("batch_number")
        if p["field_confidences"].get("batch_number") is not None:
            final_parsed["field_confidences"]["batch_number"] = p["field_confidences"]["batch_number"]

    # Overall confidence from valid (>=0) word confidences in the best run (or merged)
    valid_confs = [w["conf"] for w in (best_run["words"] if best_run else merged_words) if w["conf"] is not None and w["conf"] >= 0]
    overall_conf = round(sum(valid_confs) / len(valid_confs), 2) if valid_confs else None

    # Save compact debug telemetry JSON for the OCR Debug & Evaluation Mode page
    debug_runs = [
        {
            "region": r["region"],
            "variant": r["variant"],
            "psm": r["psm"],
            "raw_text": r["raw_text"],
            "average_confidence": r["average_confidence"],
            "relevance_score": r["relevance_score"],
            "extracted_batch": r["parsed"].get("batch_number"),
            "extracted_exp": r["parsed"].get("expiry_date_raw") or r["parsed"].get("expiry_date"),
            "extracted_mfg": r["parsed"].get("manufacturing_date_raw") or r["parsed"].get("manufacturing_date"),
            "extracted_name": r["parsed"].get("medicine_name"),
        }
        for r in all_runs[:30]
    ]
    debug_payload = {
        "best_variant": best_run["variant"] if best_run else None,
        "best_psm": best_run["psm"] if best_run else None,
        "best_region": best_run["region"] if best_run else None,
        "roi_filename": roi_lot_exp_filename,
        "cropped_regions": cropped_regions,
        "field_confidences": final_parsed.get("field_confidences", {}),
        "variant_runs": debug_runs,
    }
    (out_dir / f"{stem}_ocr_debug.json").write_text(json.dumps(debug_payload, indent=2), encoding="utf-8")

    return {
        "status": "completed",
        "error": None,
        "raw_text": final_raw_text,
        "words": merged_words,
        "average_confidence": overall_conf,
        "parsed": final_parsed,
        "roi_filename": roi_lot_exp_filename,
        "cropped_regions": cropped_regions,
        "variant_runs": debug_runs,
        "best_variant": debug_payload["best_variant"],
        "best_psm": debug_payload["best_psm"],
    }
