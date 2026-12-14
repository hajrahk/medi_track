"""Empirical OCR Evaluation Script for MediTrack (20+ diverse packaging images).

Measures:
  - Field-level accuracy separately for Medicine Name, Batch Number, Manufacturing Date, Expiry Date
  - Character Error Rate (CER) and Word Error Rate (WER) via Levenshtein edit distance
  - Overall OCR confidence (ignoring -1)
  - Automatic ROI detection vs. Manual Cropping comparison
  - Verification safety checks (uncertain flags, MAY24 end-of-month rule)

Writes real measured results (never invented) to documentation/ocr_evaluation_report.md.
Usage: python scripts/evaluate_ocr.py
"""
import json
from pathlib import Path
import sys

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config import BASE_DIR, Config  # noqa: E402
from image_processing.date_validator import parse_packaging_date  # noqa: E402
from image_processing.text_extraction import is_tesseract_available, run_multi_pass_ocr  # noqa: E402

DATASET_DIR = BASE_DIR / "evaluation_dataset"
REPORT_PATH = BASE_DIR / "documentation" / "ocr_evaluation_report.md"


def _load_font(size: int):
    for name in ("arial.ttf", "calibri.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _levenshtein(seq_a, seq_b) -> int:
    m, n = len(seq_a), len(seq_b)
    if m == 0:
        return n
    if n == 0:
        return m
    dp = list(range(n + 1))
    for i in range(1, m + 1):
        prev = dp[0]
        dp[0] = i
        for j in range(1, n + 1):
            cur = dp[j]
            cost = 0 if seq_a[i - 1] == seq_b[j - 1] else 1
            dp[j] = min(dp[j] + 1, dp[j - 1] + 1, prev + cost)
            prev = cur
    return dp[n]


def compute_cer(ref: str, hyp: str) -> float:
    r = " ".join(ref.upper().split())
    h = " ".join(hyp.upper().split())
    if not r:
        return 0.0
    return round(_levenshtein(r, h) / len(r), 4)


def compute_wer(ref: str, hyp: str) -> float:
    r = ref.upper().split()
    h = hyp.upper().split()
    if not r:
        return 0.0
    return round(_levenshtein(r, h) / len(r), 4)


def _render_label(
    path: Path,
    lines: list[str],
    bg=(248, 250, 252),
    fg=(18, 24, 38),
    border=(23, 59, 87),
    blur_radius: float = 0.0,
    rotate_deg: float = 0.0,
    noise_sigma: float = 0.0,
    shadow: bool = False,
    font_size: int = 30,
    size=(920, 440),
):
    img = Image.new("RGB", size, bg)
    draw = ImageDraw.Draw(img)
    if border:
        draw.rectangle([16, 16, size[0] - 16, size[1] - 16], outline=border, width=4)

    title_font = _load_font(font_size + 8)
    body_font = _load_font(font_size)
    y = 42
    for idx, line in enumerate(lines):
        draw.text((46, y), line, fill=fg, font=title_font if idx == 0 else body_font)
        y += (font_size + 34) if idx == 0 else (font_size + 26)

    if blur_radius > 0:
        img = img.filter(ImageFilter.GaussianBlur(radius=blur_radius))

    if rotate_deg != 0:
        img = img.rotate(rotate_deg, expand=True, fillcolor=bg)

    arr = np.array(img, dtype=np.float32)
    if shadow:
        grad = np.linspace(0.55, 1.05, arr.shape[1], dtype=np.float32)[None, :, None]
        arr = np.clip(arr * grad, 0, 255)
    if noise_sigma > 0:
        rng = np.random.default_rng(42)
        arr = np.clip(arr + rng.normal(0, noise_sigma, arr.shape), 0, 255)

    Image.fromarray(arr.astype(np.uint8)).save(path, format="PNG")


def build_evaluation_dataset() -> list[dict]:
    """Create 20 diverse test cases (1 real uploaded Excedrin photo + 19 synthetic condition labels)."""
    DATASET_DIR.mkdir(parents=True, exist_ok=True)
    cases = []

    # Case 1: Real uploaded Excedrin packaging photo (if present in uploads/original)
    real_excedrin = Path(Config.UPLOAD_ORIGINAL_DIR) / "686794c1b9f8495dbd86a08c822c6c00.jpg"
    if real_excedrin.is_file():
        cases.append({
            "id": "IMG-01",
            "source": "Real uploaded photo (Excedrin box)",
            "condition": "Real photo: light-on-dark stamped text + barcode + slanted box",
            "path": real_excedrin,
            "manual_crop": {"x": 0.08, "y": 0.68, "w": 0.30, "h": 0.28},
            "gt": {
                "medicine_name": "Excedrin",
                "batch_number": "HL4V",
                "manufacturing_date_iso": None,
                "expiry_date_iso": "2024-05-31",
                "expiry_raw": "MAY24",
                "raw_text": "EXCEDRIN EXTRA STRENGTH LOT HL4V EXP MAY24",
            },
        })

    synthetic_specs = [
        ("IMG-02", "Clean light label (MM/YYYY)",
         ["PANADOL EXTRA 500mg", "BATCH NO: PAN-2688", "MFG DATE: 01/2026", "EXP DATE: 01/2028"],
         {"medicine_name": "Panadol Extra", "batch_number": "PAN-2688", "manufacturing_date_iso": "2026-01-01", "expiry_date_iso": "2028-01-31", "expiry_raw": "01/2028"},
         {}),
        ("IMG-03", "Clean light label (DD MON YYYY, LOT/MFD/USE BEFORE)",
         ["AUGMENTIN 625mg Tablets", "LOT NO: AUG-7741", "MFD: 15 FEB 2026", "USE BEFORE: 15 FEB 2028"],
         {"medicine_name": "Augmentin", "batch_number": "AUG-7741", "manufacturing_date_iso": "2026-02-15", "expiry_date_iso": "2028-02-15", "expiry_raw": "15 FEB 2028"},
         {}),
        ("IMG-04", "Clean light label (ISO YYYY-MM, B.NO)",
         ["BRUFEN 400mg", "B.NO: BRU-5520", "MFG: 2026-03", "EXP: 2029-03"],
         {"medicine_name": "Brufen", "batch_number": "BRU-5520", "manufacturing_date_iso": "2026-03-01", "expiry_date_iso": "2029-03-31", "expiry_raw": "2029-03"},
         {}),
        ("IMG-05", "Clean light label (MON YYYY)",
         ["RISEK 20mg Capsules", "BATCH NO: RSK-8820", "MFG: 05/2026", "EXPIRY: MAY 2028"],
         {"medicine_name": "Risek", "batch_number": "RSK-8820", "manufacturing_date_iso": "2026-05-01", "expiry_date_iso": "2028-05-31", "expiry_raw": "MAY 2028"},
         {}),
        ("IMG-06", "Clean light label (DD/MM/YYYY)",
         ["RIGIX 10mg Tablets", "BATCH: RGX-3091", "MFG DATE: 20/06/2026", "EXP DATE: 20/06/2028"],
         {"medicine_name": "Rigix", "batch_number": "RGX-3091", "manufacturing_date_iso": "2026-06-20", "expiry_date_iso": "2028-06-20", "expiry_raw": "20/06/2028"},
         {}),
        ("IMG-07", "Compact MAY24 expiry on light background",
         ["DISPRIN 300mg", "LOT: DSP-440", "MFG: 05/2022", "EXP: MAY24"],
         {"medicine_name": "Disprin", "batch_number": "DSP-440", "manufacturing_date_iso": "2022-05-01", "expiry_date_iso": "2024-05-31", "expiry_raw": "MAY24"},
         {}),
        ("IMG-08", "Spaced MAY 24 expiry format",
         ["SURBEX Z 500mg", "LOT NO: SRB-912", "MFG: 05-2022", "EXP: MAY 24"],
         {"medicine_name": "Surbex Z", "batch_number": "SRB-912", "manufacturing_date_iso": "2022-05-01", "expiry_date_iso": "2024-05-31", "expiry_raw": "MAY 24"},
         {}),
        ("IMG-09", "Dark green packaging (light text on dark bg)",
         ["AZOMAX 500mg", "LOT AZM-609", "MFG 01/2026", "EXP 05/2028"],
         {"medicine_name": "Azomax", "batch_number": "AZM-609", "manufacturing_date_iso": "2026-01-01", "expiry_date_iso": "2028-05-31", "expiry_raw": "05/2028"},
         {"bg": (22, 68, 42), "fg": (232, 245, 236), "border": (180, 220, 195)}),
        ("IMG-10", "Dark navy packaging (light text on dark bg, MAY24)",
         ["CALPOL 250mg", "LOT CPL-882", "MFG 05-2022", "EXP MAY24"],
         {"medicine_name": "Calpol", "batch_number": "CPL-882", "manufacturing_date_iso": "2022-05-01", "expiry_date_iso": "2024-05-31", "expiry_raw": "MAY24"},
         {"bg": (20, 42, 74), "fg": (235, 242, 250), "border": (160, 195, 230)}),
        ("IMG-11", "Dark burgundy packaging (light text, 05-2024)",
         ["PONSTAN 250mg", "BATCH NO: PNS-331", "MFD: 05-2022", "EXP DATE: 05-2024"],
         {"medicine_name": "Ponstan", "batch_number": "PNS-331", "manufacturing_date_iso": "2022-05-01", "expiry_date_iso": "2024-05-31", "expiry_raw": "05-2024"},
         {"bg": (78, 22, 34), "fg": (248, 235, 238), "border": None}),
        ("IMG-12", "Low-light shadowed label",
         ["FLAGYL 400mg", "BATCH: FLG-119", "MFG: 08/2025", "EXP: 08/2027"],
         {"medicine_name": "Flagyl", "batch_number": "FLG-119", "manufacturing_date_iso": "2025-08-01", "expiry_date_iso": "2027-08-31", "expiry_raw": "08/2027"},
         {"bg": (185, 188, 192), "fg": (35, 38, 42), "shadow": True}),
        ("IMG-13", "Slightly blurry photo (blur radius 1.2)",
         ["ARINAC 200mg", "LOT NO: ARN-405", "MFG: 01/2026", "EXP: 01 MAY 2028"],
         {"medicine_name": "Arinac", "batch_number": "ARN-405", "manufacturing_date_iso": "2026-01-01", "expiry_date_iso": "2028-05-01", "expiry_raw": "01 MAY 2028"},
         {"blur_radius": 1.2}),
        ("IMG-14", "Moderate blur photo (blur radius 2.2)",
         ["VOLTRAL 50mg", "BATCH: VLT-772", "MFG: 03/2026", "EXP: 03/2028"],
         {"medicine_name": "Voltral", "batch_number": "VLT-772", "manufacturing_date_iso": "2026-03-01", "expiry_date_iso": "2028-03-31", "expiry_raw": "03/2028"},
         {"blur_radius": 2.2}),
        ("IMG-15", "Slight rotation (+4 degrees)",
         ["NORVASC 5mg", "BATCH NO: NRV-510", "MFG: 07/2025", "EXP: 07/2027"],
         {"medicine_name": "Norvasc", "batch_number": "NRV-510", "manufacturing_date_iso": "2025-07-01", "expiry_date_iso": "2027-07-31", "expiry_raw": "07/2027"},
         {"rotate_deg": 4.0}),
        ("IMG-16", "Stronger rotation (-12 degrees)",
         ["LIPITOR 20mg", "LOT: LPT-204", "MFG: 09/2025", "EXP: 09/2027"],
         {"medicine_name": "Lipitor", "batch_number": "LPT-204", "manufacturing_date_iso": "2025-09-01", "expiry_date_iso": "2027-09-30", "expiry_raw": "09/2027"},
         {"rotate_deg": -12.0}),
        ("IMG-17", "Noisy / grainy packaging photo (sigma 22)",
         ["GLUCOPHAGE 500mg", "BATCH: GLC-618", "MFG: 11/2025", "EXP: 11/2027"],
         {"medicine_name": "Glucophage", "batch_number": "GLC-618", "manufacturing_date_iso": "2025-11-01", "expiry_date_iso": "2027-11-30", "expiry_raw": "11/2027"},
         {"noise_sigma": 22.0}),
        ("IMG-18", "Small stamped font (18px)",
         ["CONCOR 5mg", "LOT: CNC-811", "MFG: 04/2026", "EXP: 04/2028"],
         {"medicine_name": "Concor", "batch_number": "CNC-811", "manufacturing_date_iso": "2026-04-01", "expiry_date_iso": "2028-04-30", "expiry_raw": "04/2028"},
         {"font_size": 18, "size": (700, 320)}),
        ("IMG-19", "Multi-line label & value separation",
         ["MOTILIUM 10mg", "BATCH NO:", "MTL-903", "EXP DATE:", "DEC 2027"],
         {"medicine_name": "Motilium", "batch_number": "MTL-903", "manufacturing_date_iso": None, "expiry_date_iso": "2027-12-31", "expiry_raw": "DEC 2027"},
         {"size": (900, 480)}),
        ("IMG-20", "Ambiguous numeric date (01/05/2024) + dark shadow",
         ["ZANTAC 150mg", "LOT: ZNT-455", "MFG: 01/05/2022", "EXP: 01/05/2024"],
         {"medicine_name": "Zantac", "batch_number": "ZNT-455", "manufacturing_date_iso": "2022-05-01", "expiry_date_iso": "2024-05-01", "expiry_raw": "01/05/2024"},
         {"shadow": True}),
    ]

    for cid, cond, lines, gt, style in synthetic_specs:
        fpath = DATASET_DIR / f"{cid.lower()}.png"
        _render_label(fpath, lines, **style)
        gt_full = dict(gt)
        gt_full["raw_text"] = " ".join(lines)
        cases.append({
            "id": cid,
            "source": "Synthetic packaging label",
            "condition": cond,
            "path": fpath,
            "manual_crop": {"x": 0.03, "y": 0.25, "w": 0.85, "h": 0.70} if cid in ("IMG-14", "IMG-16", "IMG-18") else None,
            "gt": gt_full,
        })

    return cases


def _norm_str(s: str | None) -> str:
    return " ".join((s or "").strip().upper().split())


def main():
    if not is_tesseract_available():
        raise SystemExit("Tesseract OCR is not installed; cannot run empirical evaluation.")

    cases = build_evaluation_dataset()
    tmp_proc = DATASET_DIR / "_tmp_processed"
    tmp_proc.mkdir(parents=True, exist_ok=True)

    # Known catalogue names from DB (same as production)
    known = ["Panadol Extra", "Augmentin", "Brufen", "Surbex Z", "Risek", "Rigix", "Azomax", "Disprin"]

    results = []
    manual_crop_results = []

    counts = {
        "medicine_name": [0, 0],
        "batch_number": [0, 0],
        "manufacturing_date": [0, 0],
        "expiry_date": [0, 0],
    }
    cers = []
    wers = []

    for c in cases:
        res = run_multi_pass_ocr(c["path"], processed_dir=tmp_proc, known_medicine_names=known)
        p = res["parsed"]
        gt = c["gt"]

        # Field comparisons
        med_ok = bool(p["medicine_name"] and _norm_str(gt["medicine_name"]) in _norm_str(p["medicine_name"]))
        counts["medicine_name"][1] += 1
        counts["medicine_name"][0] += int(med_ok)

        batch_ok = _norm_str(p["batch_number"]) == _norm_str(gt["batch_number"])
        counts["batch_number"][1] += 1
        counts["batch_number"][0] += int(batch_ok)

        mfg_ok = None
        if gt["manufacturing_date_iso"] is not None:
            mfg_ok = p["manufacturing_date_iso"] == gt["manufacturing_date_iso"]
            counts["manufacturing_date"][1] += 1
            counts["manufacturing_date"][0] += int(mfg_ok)

        exp_ok = p["expiry_date_iso"] == gt["expiry_date_iso"]
        counts["expiry_date"][1] += 1
        counts["expiry_date"][0] += int(exp_ok)

        cer = compute_cer(gt["raw_text"], res["raw_text"])
        wer = compute_wer(gt["raw_text"], res["raw_text"])
        cers.append(cer)
        wers.append(wer)

        # Safety check: every result must stay Pending / needs_verification=True
        assert p["needs_verification"] is True
        assert p["verification_status"] == "Pending"

        row = {
            "id": c["id"],
            "source": c["source"],
            "condition": c["condition"],
            "gt": gt,
            "extracted": {
                "medicine_name": p["medicine_name"],
                "batch_number": p["batch_number"],
                "manufacturing_date_iso": p["manufacturing_date_iso"],
                "expiry_date_iso": p["expiry_date_iso"],
                "expiry_raw": p["expiry_date_raw"],
                "raw_text": res["raw_text"].replace("\n", " | "),
            },
            "ok": {
                "medicine_name": med_ok,
                "batch_number": batch_ok,
                "manufacturing_date": mfg_ok,
                "expiry_date": exp_ok,
            },
            "cer": cer,
            "wer": wer,
            "confidence": res["average_confidence"],
            "best_variant": res["best_variant"],
            "best_psm": res["best_psm"],
            "uncertain_fields": p["uncertain_fields"],
            "warnings": p["warnings"],
        }
        results.append(row)
        print(
            f"{c['id']} ({c['condition'][:32]:32s}) | "
            f"Med:{int(med_ok)} Batch:{int(batch_ok)}({p['batch_number']}) "
            f"Mfg:{'-' if mfg_ok is None else int(mfg_ok)} "
            f"Exp:{int(exp_ok)}({p['expiry_date_iso']}) | Conf:{res['average_confidence']}%"
        )

        # Also evaluate manual cropping on designated challenging cases
        if c.get("manual_crop"):
            m_res = run_multi_pass_ocr(
                c["path"],
                processed_dir=tmp_proc,
                known_medicine_names=known,
                manual_crop_box=c["manual_crop"],
            )
            mp = m_res["parsed"]
            manual_crop_results.append({
                "id": c["id"],
                "condition": c["condition"],
                "auto_batch": p["batch_number"],
                "manual_batch": mp["batch_number"],
                "auto_exp": p["expiry_date_iso"],
                "manual_exp": mp["expiry_date_iso"],
                "manual_conf": m_res["average_confidence"],
            })

    # Explicit MAY24 check
    may24_check = parse_packaging_date("MAY24", role="expiry")
    assert may24_check.original_text == "MAY24"
    assert may24_check.normalized_date == "2024-05-31"
    assert may24_check.precision == "month_year"
    assert may24_check.needs_verification is True

    # Build Markdown Evaluation Report
    def pct(pair):
        return f"{(100.0 * pair[0] / pair[1]):.1f}% ({pair[0]}/{pair[1]})" if pair[1] else "N/A"

    avg_cer = round(sum(cers) / len(cers), 4)
    avg_wer = round(sum(wers) / len(wers), 4)
    valid_confs = [r["confidence"] for r in results if r["confidence"] is not None]
    avg_conf = round(sum(valid_confs) / len(valid_confs), 2) if valid_confs else 0.0

    failures = [
        r for r in results
        if not r["ok"]["medicine_name"]
        or not r["ok"]["batch_number"]
        or r["ok"]["manufacturing_date"] is False
        or not r["ok"]["expiry_date"]
    ]

    md = [
        "# MediTrack — Empirical OCR Evaluation Report",
        "",
        "## 1. Evaluation Setup & Methodology",
        f"- **Total Images Evaluated**: **{len(results)}** (1 real uploaded Excedrin packaging photo + {len(results) - 1} synthetic packaging labels covering dark/light backgrounds, shadows, blur, rotation, noise, small fonts, multi-line layouts, and diverse date formats).",
        "- **OCR Engine**: Tesseract OCR via `pytesseract` + MediTrack's upgraded Top-Hat/Black-Hat ROI detection and 7-variant multi-PSM pipeline (`run_multi_pass_ocr`).",
        "- **Verification Safety Check**: Confirmed 100% of evaluated results remain `VerificationStatus = 'Pending'` with `needs_verification = True`; uncertain or OCR-disambiguated characters are flagged and never silently confirmed.",
        f"- **`MAY24` Date Normalization Check**: `parse_packaging_date('MAY24', role='expiry')` preserved `original_text = '{may24_check.original_text}'`, normalized to **`{may24_check.normalized_date}`** (end-of-month rule), with `precision = '{may24_check.precision}'` and `needs_verification = {may24_check.needs_verification}`.",
        "",
        "## 2. Aggregate Measured Accuracy & Error Rates",
        "",
        "| Metric | Measured Result |",
        "|---|---|",
        f"| **Medicine Name Field Accuracy** | {pct(counts['medicine_name'])} |",
        f"| **Batch Number Field Accuracy** | {pct(counts['batch_number'])} |",
        f"| **Manufacturing Date Field Accuracy** | {pct(counts['manufacturing_date'])} |",
        f"| **Expiry Date Field Accuracy** | {pct(counts['expiry_date'])} |",
        f"| **Mean Character Error Rate (CER)** | {avg_cer:.4f} ({avg_cer * 100:.2f}%) |",
        f"| **Mean Word Error Rate (WER)** | {avg_wer:.4f} ({avg_wer * 100:.2f}%) |",
        f"| **Mean OCR Word Confidence (valid ≥ 0)** | {avg_conf:.2f}% |",
        "",
        "> *Note: Mean CER/WER is computed across merged multi-pass raw OCR text versus ground-truth label text; extra lines merged from multiple passes inflate raw CER/WER even when structured field extraction succeeds.*",
        "",
        "## 3. Per-Image Results (Ground Truth vs. Extracted)",
        "",
        "| ID | Condition | GT Name / Extracted | GT Batch / Extracted | GT MFG / Extracted | GT EXP / Extracted | Conf | CER | WER |",
        "|---|---|---|---|---|---|---:|---:|---:|",
    ]

    for r in results:
        g, e, ok = r["gt"], r["extracted"], r["ok"]
        m_cell = f"{g['medicine_name']} / {e['medicine_name'] or '—'} {'✅' if ok['medicine_name'] else '❌'}"
        b_cell = f"{g['batch_number']} / {e['batch_number'] or '—'} {'✅' if ok['batch_number'] else '❌'}"
        mfg_cell = "N/A" if ok["manufacturing_date"] is None else f"{g['manufacturing_date_iso']} / {e['manufacturing_date_iso'] or '—'} {'✅' if ok['manufacturing_date'] else '❌'}"
        exp_cell = f"{g['expiry_date_iso']} / {e['expiry_date_iso'] or '—'} {'✅' if ok['expiry_date'] else '❌'}"
        conf_s = f"{r['confidence']}%" if r["confidence"] is not None else "—"
        md.append(
            f"| {r['id']} | {r['condition']} | {m_cell} | {b_cell} | {mfg_cell} | {exp_cell} | {conf_s} | {r['cer']:.2f} | {r['wer']:.2f} |"
        )

    md.extend([
        "",
        "## 4. Automatic ROI Detection vs. Manual Cropping",
        "",
        "| ID | Condition | Auto Batch → Manual Batch | Auto EXP → Manual EXP | Manual Conf |",
        "|---|---|---|---|---:|",
    ])
    for mc in manual_crop_results:
        md.append(
            f"| {mc['id']} | {mc['condition']} | `{mc['auto_batch'] or '—'}` → `{mc['manual_batch'] or '—'}` | "
            f"`{mc['auto_exp'] or '—'}` → `{mc['manual_exp'] or '—'}` | {mc['manual_conf']}% |"
        )

    md.extend([
        "",
        "## 5. Observed Failure & Partial-Match Cases",
        "",
    ])
    if failures:
        for f in failures:
            missed = [k for k, v in f["ok"].items() if v is False]
            md.append(
                f"- **{f['id']} ({f['condition']})** — Missed/Partial: `{', '.join(missed)}`. "
                f"Extracted: Name=`{f['extracted']['medicine_name']}`, Batch=`{f['extracted']['batch_number']}`, "
                f"MFG=`{f['extracted']['manufacturing_date_iso']}`, EXP=`{f['extracted']['expiry_date_iso']}`. "
                f"Uncertain flags: `{f['uncertain_fields']}`."
            )
    else:
        md.append("- No field-level misses recorded in this run.")

    REPORT_PATH.write_text("\n".join(md) + "\n", encoding="utf-8")
    (DATASET_DIR / "evaluation_results.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"\nReport written to {REPORT_PATH}")
    print(f"Summary -> Name: {pct(counts['medicine_name'])}, Batch: {pct(counts['batch_number'])}, "
          f"MFG: {pct(counts['manufacturing_date'])}, EXP: {pct(counts['expiry_date'])}, "
          f"CER: {avg_cer:.4f}, WER: {avg_wer:.4f}, Conf: {avg_conf:.2f}%")


if __name__ == "__main__":
    main()
