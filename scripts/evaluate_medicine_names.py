"""Independent 20-image Medicine-Name OCR Evaluation Script.

Clearly distinguishes real photographed packaging images from synthetic test labels
and evaluates 20 genuinely different medicine products (no repeated transforms of the same medicine).
Writes real measured results to documentation/medicine_name_evaluation_report.md.
"""
from pathlib import Path
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config import BASE_DIR, Config  # noqa: E402
from image_processing.medicine_name_extractor import extract_medicine_name  # noqa: E402
from image_processing.text_extraction import is_tesseract_available  # noqa: E402

OUT_DIR = BASE_DIR / "evaluation_dataset" / "medicine_names"
REPORT_PATH = BASE_DIR / "documentation" / "medicine_name_evaluation_report.md"


def _font(size: int, style: str = "regular"):
    candidates = {
        "regular": ("arial.ttf", "calibri.ttf", "DejaVuSans.ttf"),
        "bold": ("arialbd.ttf", "calibrib.ttf", "DejaVuSans-Bold.ttf"),
        "italic": ("ariali.ttf", "georgiai.ttf", "arial.ttf"),
        "serif": ("timesbd.ttf", "georgia.ttf", "arial.ttf"),
    }.get(style, ("arial.ttf",))
    for name in candidates:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _make_card(path: Path, title: str, subtitle: str, extra: str, bg, fg, accent, font_size=54, style="bold", angle=0.0, low_light=False, blur=0.0):
    img = Image.new("RGB", (920, 440), bg)
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, 0, 920, 18], fill=accent)
    draw.rectangle([0, 422, 920, 440], fill=accent)
    draw.text((48, 65), title, fill=fg, font=_font(font_size, style))
    if subtitle:
        draw.text((48, 65 + font_size + 24), subtitle, fill=accent, font=_font(max(24, font_size - 20), "bold"))
    if extra:
        draw.text((48, 315), extra, fill=fg, font=_font(22, "regular"))
    if blur > 0:
        img = img.filter(ImageFilter.GaussianBlur(radius=blur))
    if angle != 0:
        img = img.rotate(angle, expand=True, fillcolor=bg)
    if low_light:
        arr = np.clip(np.array(img, dtype=np.float32) * 0.58, 0, 255).astype(np.uint8)
        img = Image.fromarray(arr)
    img.save(path, format="PNG")


def build_cases() -> list[dict]:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    cases = []

    real_excedrin = Path(Config.UPLOAD_ORIGINAL_DIR) / "686794c1b9f8495dbd86a08c822c6c00.jpg"
    if real_excedrin.is_file():
        cases.append({
            "id": "MN-01",
            "type": "Real Photograph",
            "condition": "Angled 3D box, stylized font, barcode + LOT/EXP",
            "gt_name": "Excedrin",
            "path": real_excedrin,
        })

    # 19 genuinely distinct medicine names with varied typography, colors, lighting, angles, sizes
    specs = [
        ("MN-02", "Large bold dark-on-white", "Panadol", "PANADOL", "EXTRA 500mg", "100 Tablets | LOT P123 EXP 01/2028", (250, 250, 250), (20, 20, 20), (200, 30, 30), 64, "bold", 0, False, 0),
        ("MN-03", "Colored blue title on cream", "Augmentin", "AUGMENTIN", "625mg Tablets", "12 Tablets | LOT A881 EXP 08/2027", (252, 248, 240), (18, 68, 145), (21, 154, 145), 58, "bold", 0, False, 0),
        ("MN-04", "Colored magenta title", "Brufen", "BRUFEN", "400mg Tablets", "30 Tablets | BATCH B402 EXP 06/2028", (255, 255, 255), (175, 20, 95), (175, 20, 95), 60, "bold", 0, False, 0),
        ("MN-05", "Serif font title", "Risek", "RISEK", "20mg Capsules", "14 Capsules | LOT R310 EXP 09/2027", (245, 248, 252), (25, 45, 80), (40, 120, 180), 62, "serif", 0, False, 0),
        ("MN-06", "Light-on-dark green packaging", "Azomax", "AZOMAX", "500mg Capsules", "6 Capsules | LOT AZ609 EXP 11/2027", (20, 72, 48), (242, 250, 245), (160, 220, 180), 58, "bold", 0, False, 0),
        ("MN-07", "Light-on-dark navy packaging", "Surbex", "SURBEX Z", "500mg Tablets", "30 Tablets | LOT SB701 EXP 04/2028", (18, 40, 78), (240, 246, 255), (235, 175, 40), 56, "bold", 0, False, 0),
        ("MN-08", "Small product name (26px)", "Rigix", "RIGIX 10mg", "Antiallergic Tablets", "30 Tablets | LOT RG204 EXP 02/2028", (252, 252, 252), (25, 25, 25), (30, 130, 190), 26, "bold", 0, False, 0),
        ("MN-09", "Angled packaging (+7 deg)", "Disprin", "DISPRIN", "300mg Dispersible", "100 Tablets | LOT DP109 EXP 03/2027", (248, 250, 252), (20, 50, 90), (200, 40, 40), 58, "bold", 7.0, False, 0),
        ("MN-10", "Angled packaging (-8 deg)", "Calpol", "CALPOL", "250mg Suspension", "120 ml | LOT CP882 EXP 05/2028", (255, 248, 250), (140, 25, 110), (140, 25, 110), 58, "bold", -8.0, False, 0),
        ("MN-11", "Low-light photograph", "Ponstan", "PONSTAN", "FORTE 500mg", "20 Tablets | LOT PN331 EXP 07/2028", (235, 238, 242), (25, 30, 40), (30, 90, 150), 56, "bold", 0, True, 0),
        ("MN-12", "Low-light + dark background", "Flagyl", "FLAGYL", "400mg Tablets", "20 Tablets | LOT FL119 EXP 10/2027", (40, 55, 75), (235, 240, 248), (100, 180, 210), 56, "bold", 0, True, 0),
        ("MN-13", "Stylized italic title", "Arinac", "Arinac", "FORTE Tablets", "20 Tablets | LOT AR405 EXP 12/2027", (250, 252, 255), (30, 60, 110), (210, 90, 25), 60, "italic", 0, False, 0),
        ("MN-14", "Multi-line product title + variant", "Voltral", "VOLTRAL", "EXTRA STRENGTH 50mg", "20 Tablets | LOT VL772 EXP 03/2028", (255, 255, 255), (20, 40, 90), (220, 110, 20), 58, "bold", 0, False, 0),
        ("MN-15", "Slight blur (radius 1.4)", "Norvasc", "NORVASC", "5mg Tablets", "30 Tablets | LOT NR510 EXP 07/2027", (248, 250, 252), (20, 30, 45), (30, 110, 160), 56, "bold", 0, False, 1.4),
        ("MN-16", "Colored green on pale yellow", "Lipitor", "LIPITOR", "20mg Tablets", "30 Tablets | LOT LP204 EXP 09/2027", (252, 250, 228), (18, 95, 55), (18, 95, 55), 58, "bold", 0, False, 0),
        ("MN-17", "Long product name", "Glucophage", "GLUCOPHAGE", "500mg Tablets", "50 Tablets | LOT GL618 EXP 11/2027", (250, 250, 252), (25, 35, 55), (0, 120, 150), 52, "bold", 0, False, 0),
        ("MN-18", "Dark red background, white text", "Concor", "CONCOR", "5mg Tablets", "30 Tablets | LOT CN811 EXP 04/2028", (110, 20, 30), (252, 245, 245), (240, 190, 100), 58, "bold", 0, False, 0),
        ("MN-19", "Two-line title with generic below", "Motilium", "MOTILIUM", "Domperidone 10mg", "30 Tablets | LOT MT903 EXP 12/2027", (246, 250, 252), (22, 55, 95), (21, 154, 145), 56, "bold", 0, False, 0),
        ("MN-20", "Steeper angle (-12 deg) + blur", "Zantac", "ZANTAC", "150mg Tablets", "20 Tablets | LOT ZN455 EXP 05/2028", (250, 250, 250), (35, 35, 45), (180, 40, 40), 56, "bold", -12.0, False, 1.0),
    ]

    for cid, cond, gt, title, sub, ext, bg, fg, acc, fsz, sty, ang, ll, blr in specs:
        fpath = OUT_DIR / f"{cid.lower()}.png"
        _make_card(fpath, title, sub, ext, bg, fg, acc, font_size=fsz, style=sty, angle=ang, low_light=ll, blur=blr)
        cases.append({"id": cid, "type": "Synthetic Test Label", "condition": cond, "gt_name": gt, "path": fpath})

    return cases


def main():
    if not is_tesseract_available():
        raise SystemExit("Tesseract OCR not installed.")

    cases = build_cases()
    tmp_dir = OUT_DIR / "_tmp_proc"
    tmp_dir.mkdir(parents=True, exist_ok=True)

    rows = []
    real_exact = real_total = 0
    synth_exact = synth_norm = synth_total = 0

    for c in cases:
        res = extract_medicine_name(c["path"], processed_dir=tmp_dir)
        cand = res.get("medicine_name") or ""
        gt = c["gt_name"]
        exact = cand.strip().lower() == gt.strip().lower()
        norm_ok = exact or (gt.lower() in cand.lower()) or (cand.lower() in gt.lower() and len(cand) >= 4)

        if c["type"] == "Real Photograph":
            real_total += 1
            real_exact += int(exact)
        else:
            synth_total += 1
            synth_exact += int(exact)
            synth_norm += int(norm_ok)

        reason = "" if norm_ok else (res.get("selection_reason") or "Missed / low-contrast or angled text")
        rows.append({
            "id": c["id"], "type": c["type"], "condition": c["condition"],
            "gt": gt, "cand": cand or "—", "variant": res.get("product_variant") or "—",
            "exact": exact, "norm": norm_ok, "conf": res.get("confidence"), "reason": reason,
        })
        print(f"{c['id']} [{c['type'][:4]}] {gt:12s} -> {cand or 'None':14s} | Exact:{int(exact)} Norm:{int(norm_ok)} Conf:{res.get('confidence')}%")

    total_exact = real_exact + synth_exact
    total_norm = real_exact + synth_norm
    total_n = real_total + synth_total

    md = [
        "# MediTrack — Independent Medicine-Name OCR Evaluation Report",
        "",
        "## 1. Dataset Composition (20 Independent Medicine Products)",
        f"- **Real Photographed Packaging**: **{real_total}** (`MN-01`: uploaded Excedrin Extra Strength 3D box photo)",
        f"- **Synthetic Test Labels (Independent Medicines)**: **{synth_total}** (`MN-02` through `MN-20`, each a distinct medicine name across varied typography, colors, dark/light backgrounds, low light, blur, small font, and ±7° to -12° angles)",
        "- **No repeated transformations of the same image** are counted as separate samples.",
        "",
        "## 2. Measured Accuracy Summary",
        "",
        "| Subset | Exact Match | Normalized Match |",
        "|---|---|---|",
        f"| **Real Photographed Images** | {real_exact}/{real_total} ({100.0*real_exact/max(1,real_total):.1f}%) | {real_exact}/{real_total} ({100.0*real_exact/max(1,real_total):.1f}%) |",
        f"| **Synthetic Test Labels (19 distinct medicines)** | {synth_exact}/{synth_total} ({100.0*synth_exact/max(1,synth_total):.1f}%) | {synth_norm}/{synth_total} ({100.0*synth_norm/max(1,synth_total):.1f}%) |",
        f"| **Combined (20 independent images)** | {total_exact}/{total_n} ({100.0*total_exact/max(1,total_n):.1f}%) | {total_norm}/{total_n} ({100.0*total_norm/max(1,total_n):.1f}%) |",
        "",
        "## 3. Per-Image Results",
        "",
        "| ID | Source Type | Condition | Ground Truth | OCR Candidate | Variant | Exact | Norm | Conf | Failure / Notes |",
        "|---|---|---|---|---|---|:-:|:-:|---:|---|",
    ]
    for r in rows:
        conf_s = f"{r['conf']}%" if r["conf"] is not None else "—"
        md.append(
            f"| {r['id']} | {r['type']} | {r['condition']} | {r['gt']} | {r['cand']} | {r['variant']} | "
            f"{'✅' if r['exact'] else '❌'} | {'✅' if r['norm'] else '❌'} | {conf_s} | {r['reason']} |"
        )

    REPORT_PATH.write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"\nReport written to {REPORT_PATH}")
    print(f"Real: {real_exact}/{real_total} | Synthetic Exact: {synth_exact}/{synth_total} (Norm: {synth_norm}/{synth_total})")


if __name__ == "__main__":
    main()
