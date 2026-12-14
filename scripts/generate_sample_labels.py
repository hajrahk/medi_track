"""Generate clearly-labeled synthetic medicine packaging images + ground truth for OCR testing.

Usage: python scripts/generate_sample_labels.py
"""
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

OUT_DIR = Path(__file__).resolve().parent.parent / "sample_images"

SAMPLES = [
    {
        "filename": "sample_panadol_extra.png",
        "medicine_name": "Panadol Extra",
        "strength": "500mg/65mg",
        "dosage_form": "Tablets",
        "pack_size": "100 Tablets",
        "batch_number": "PAN-2688",
        "manufacturing_date": "01/2026",
        "expiry_date": "01/2028",
        "lines": [
            "PANADOL EXTRA 500mg/65mg",
            "100 Tablets",
            "BATCH NO: PAN-2688",
            "MFG DATE: 01/2026",
            "EXP DATE: 01/2028",
        ],
    },
    {
        "filename": "sample_augmentin_625.png",
        "medicine_name": "Augmentin",
        "strength": "625mg",
        "dosage_form": "Tablets",
        "pack_size": "12 Tablets",
        "batch_number": "AUG-7741",
        "manufacturing_date": "15 FEB 2026",
        "expiry_date": "15 FEB 2028",
        "lines": [
            "AUGMENTIN 625mg Tablets",
            "12 Tablets",
            "LOT NO: AUG-7741",
            "MFD: 15 FEB 2026",
            "USE BEFORE: 15 FEB 2028",
        ],
    },
    {
        "filename": "sample_brufen_400.png",
        "medicine_name": "Brufen",
        "strength": "400mg",
        "dosage_form": "Tablets",
        "pack_size": "30 Tablets",
        "batch_number": "BRU-5520",
        "manufacturing_date": "2026-03",
        "expiry_date": "2029-03",
        "lines": [
            "BRUFEN 400mg",
            "30 Tablets",
            "B.NO: BRU-5520",
            "MFG: 2026-03",
            "EXP: 2029-03",
        ],
    },
    {
        "filename": "sample_risek_20.png",
        "medicine_name": "Risek",
        "strength": "20mg",
        "dosage_form": "Capsules",
        "pack_size": "14 Capsules",
        "batch_number": "RSK-8820",
        "manufacturing_date": "05/2026",
        "expiry_date": "05/2028",
        "lines": [
            "RISEK 20mg Capsules",
            "14 Capsules",
            "BATCH NO: RSK-8820",
            "MFG: 05/2026",
            "EXPIRY: MAY 2028",
        ],
    },
    {
        "filename": "sample_rigix_10.png",
        "medicine_name": "Rigix",
        "strength": "10mg",
        "dosage_form": "Tablets",
        "pack_size": "30 Tablets",
        "batch_number": "RGX-3091",
        "manufacturing_date": "01/06/2026",
        "expiry_date": "01/06/2028",
        "lines": [
            "RIGIX 10mg",
            "30 Tablets",
            "BATCH: RGX-3091",
            "MFG DATE: 01/06/2026",
            "EXP DATE: 01/06/2028",
        ],
    },
]


def _load_font(size: int):
    for name in ("arial.ttf", "DejaVuSans.ttf", "calibri.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    title_font = _load_font(36)
    body_font = _load_font(28)

    gt = []
    for s in SAMPLES:
        img = Image.new("RGB", (900, 420), (248, 250, 252))
        draw = ImageDraw.Draw(img)
        draw.rectangle([18, 18, 882, 402], outline=(23, 59, 87), width=4)
        y = 45
        for idx, line in enumerate(s["lines"]):
            draw.text((48, y), line, fill=(15, 23, 42), font=title_font if idx == 0 else body_font)
            y += 66 if idx == 0 else 58
        img.save(OUT_DIR / s["filename"], format="PNG")
        gt.append({k: v for k, v in s.items() if k != "lines"})

    (OUT_DIR / "ground_truth.json").write_text(json.dumps({"note": "Synthetic sample labels for OCR testing", "samples": gt}, indent=2), encoding="utf-8")
    print(f"Generated {len(SAMPLES)} synthetic test labels in {OUT_DIR}")


if __name__ == "__main__":
    main()
