# MediTrack — Empirical OCR Evaluation Report

## 1. Evaluation Setup & Methodology
- **Total Images Evaluated**: **20** (1 real uploaded Excedrin packaging photo + 19 synthetic packaging labels covering dark/light backgrounds, shadows, blur, rotation, noise, small fonts, multi-line layouts, and diverse date formats).
- **OCR Engine**: Tesseract OCR via `pytesseract` + MediTrack's upgraded Top-Hat/Black-Hat ROI detection and 7-variant multi-PSM pipeline (`run_multi_pass_ocr`).
- **Verification Safety Check**: Confirmed 100% of evaluated results remain `VerificationStatus = 'Pending'` with `needs_verification = True`; uncertain or OCR-disambiguated characters are flagged and never silently confirmed.
- **`MAY24` Date Normalization Check**: `parse_packaging_date('MAY24', role='expiry')` preserved `original_text = 'MAY24'`, normalized to **`2024-05-31`** (end-of-month rule), with `precision = 'month_year'` and `needs_verification = True`.

## 2. Aggregate Measured Accuracy & Error Rates

| Metric | Measured Result |
|---|---|
| **Medicine Name Field Accuracy** | 90.0% (18/20) |
| **Batch Number Field Accuracy** | 90.0% (18/20) |
| **Manufacturing Date Field Accuracy** | 88.9% (16/18) |
| **Expiry Date Field Accuracy** | 100.0% (20/20) |
| **Mean Character Error Rate (CER)** | 0.2699 (26.99%) |
| **Mean Word Error Rate (WER)** | 0.4379 (43.79%) |
| **Mean OCR Word Confidence (valid ≥ 0)** | 91.77% |

> *Note: Mean CER/WER is computed across merged multi-pass raw OCR text versus ground-truth label text; extra lines merged from multiple passes inflate raw CER/WER even when structured field extraction succeeds.*

## 3. Per-Image Results (Ground Truth vs. Extracted)

| ID | Condition | GT Name / Extracted | GT Batch / Extracted | GT MFG / Extracted | GT EXP / Extracted | Conf | CER | WER |
|---|---|---|---|---|---|---:|---:|---:|
| IMG-01 | Real photo: light-on-dark stamped text + barcode + slanted box | Excedrin / — ❌ | HL4V / HLYV ❌ | N/A | 2024-05-31 / 2024-05-31 ✅ | 69.75% | 1.31 | 2.29 |
| IMG-02 | Clean light label (MM/YYYY) | Panadol Extra / Panadol Extra ✅ | PAN-2688 / PAN-2688 ✅ | 2026-01-01 / 2026-01-01 ✅ | 2028-01-31 / 2028-01-31 ✅ | 94.92% | 0.00 | 0.00 |
| IMG-03 | Clean light label (DD MON YYYY, LOT/MFD/USE BEFORE) | Augmentin / Augmentin ✅ | AUG-7741 / AUG-7741 ✅ | 2026-02-15 / 2026-02-15 ✅ | 2028-02-15 / 2028-02-15 ✅ | 95.07% | 0.00 | 0.00 |
| IMG-04 | Clean light label (ISO YYYY-MM, B.NO) | Brufen / Brufen ✅ | BRU-5520 / BRU-5520 ✅ | 2026-03-01 / 2026-03-01 ✅ | 2029-03-31 / 2029-03-31 ✅ | 94.25% | 0.00 | 0.00 |
| IMG-05 | Clean light label (MON YYYY) | Risek / Risek ✅ | RSK-8820 / RSK-8820 ✅ | 2026-05-01 / 2026-05-01 ✅ | 2028-05-31 / 2028-05-31 ✅ | 94.82% | 0.00 | 0.00 |
| IMG-06 | Clean light label (DD/MM/YYYY) | Rigix / Rigix ✅ | RGX-3091 / RGX-3091 ✅ | 2026-06-20 / 2026-06-20 ✅ | 2028-06-20 / 2028-06-20 ✅ | 94.82% | 0.00 | 0.00 |
| IMG-07 | Compact MAY24 expiry on light background | Disprin / Disprin ✅ | DSP-440 / DSP-440 ✅ | 2022-05-01 / 2022-05-01 ✅ | 2024-05-31 / 2024-05-31 ✅ | 93.0% | 0.00 | 0.00 |
| IMG-08 | Spaced MAY 24 expiry format | Surbex Z / Surbex Z ✅ | SRB-912 / SRB-912 ✅ | 2022-05-01 / 2022-05-01 ✅ | 2024-05-31 / 2024-05-31 ✅ | 94.18% | 0.00 | 0.00 |
| IMG-09 | Dark green packaging (light text on dark bg) | Azomax / Azomax ✅ | AZM-609 / AZM-609 ✅ | 2026-01-01 / 2026-01-01 ✅ | 2028-05-31 / 2028-05-31 ✅ | 94.38% | 0.00 | 0.00 |
| IMG-10 | Dark navy packaging (light text on dark bg, MAY24) | Calpol / Calpol ✅ | CPL-882 / CPL-882 ✅ | 2022-05-01 / 2022-05-01 ✅ | 2024-05-31 / 2024-05-31 ✅ | 93.0% | 0.00 | 0.00 |
| IMG-11 | Dark burgundy packaging (light text, 05-2024) | Ponstan / Ponstan ✅ | PNS-331 / PNS-331 ✅ | 2022-05-01 / 2022-05-01 ✅ | 2024-05-31 / 2024-05-31 ✅ | 94.3% | 0.00 | 0.00 |
| IMG-12 | Low-light shadowed label | Flagyl / Flagyl ✅ | FLG-119 / FLG-119 ✅ | 2025-08-01 / 2025-08-01 ✅ | 2027-08-31 / 2027-08-31 ✅ | 94.12% | 0.08 | 0.25 |
| IMG-13 | Slightly blurry photo (blur radius 1.2) | Arinac / Arinac ✅ | ARN-405 / ARN-405 ✅ | 2026-01-01 / 2026-01-01 ✅ | 2028-05-01 / 2028-05-01 ✅ | 94.64% | 0.00 | 0.00 |
| IMG-14 | Moderate blur photo (blur radius 2.2) | Voltral / Voltral ✅ | VLT-772 / VLT-772 ✅ | 2026-03-01 / 2026-03-01 ✅ | 2028-03-31 / 2028-03-31 ✅ | 93.88% | 0.00 | 0.00 |
| IMG-15 | Slight rotation (+4 degrees) | Norvasc / Norvasc ✅ | NRV-510 / NRV-510 ✅ | 2025-07-01 / 2025-07-01 ✅ | 2027-07-31 / 2027-07-31 ✅ | 93.56% | 0.24 | 0.22 |
| IMG-16 | Stronger rotation (-12 degrees) | Lipitor / Pitor ❌ | LPT-204 / — ❌ | 2025-09-01 / 2026-09-01 ❌ | 2027-09-30 / 2027-09-30 ✅ | 70.5% | 3.22 | 5.50 |
| IMG-17 | Noisy / grainy packaging photo (sigma 22) | Glucophage / Glucophage ✅ | GLC-618 / GLC-618 ✅ | 2025-11-01 / 2025-11-01 ✅ | 2027-11-30 / 2027-11-30 ✅ | 94.38% | 0.00 | 0.00 |
| IMG-18 | Small stamped font (18px) | Concor / Concor ✅ | CNC-811 / CNC-811 ✅ | 2026-04-01 / 2026-04-01 ✅ | 2028-04-30 / 2028-04-30 ✅ | 93.5% | 0.00 | 0.00 |
| IMG-19 | Multi-line label & value separation | Motilium / Motilium ✅ | MTL-903 / MTL-903 ✅ | N/A | 2027-12-31 / 2027-12-31 ✅ | 95.33% | 0.00 | 0.00 |
| IMG-20 | Ambiguous numeric date (01/05/2024) + dark shadow | Zantac / Zantac ✅ | ZNT-455 / ZNT-455 ✅ | 2022-05-01 / — ❌ | 2024-05-01 / 2024-05-01 ✅ | 93.0% | 0.56 | 0.50 |

## 4. Automatic ROI Detection vs. Manual Cropping

| ID | Condition | Auto Batch → Manual Batch | Auto EXP → Manual EXP | Manual Conf |
|---|---|---|---|---:|
| IMG-01 | Real photo: light-on-dark stamped text + barcode + slanted box | `HLYV` → `HUEY` | `2024-05-31` → `2024-05-31` | 51.75% |
| IMG-14 | Moderate blur photo (blur radius 2.2) | `VLT-772` → `VLT-772` | `2028-03-31` → `2028-03-31` | 94.0% |
| IMG-16 | Stronger rotation (-12 degrees) | `—` → `—` | `2027-09-30` → `—` | 31.75% |
| IMG-18 | Small stamped font (18px) | `CNC-811` → `CNC-811` | `2028-04-30` → `2028-04-30` | 94.67% |

## 5. Observed Failure & Partial-Match Cases

- **IMG-01 (Real photo: light-on-dark stamped text + barcode + slanted box)** — Missed/Partial: `medicine_name, batch_number`. Extracted: Name=`None`, Batch=`HLYV`, MFG=`None`, EXP=`2024-05-31`. Uncertain flags: `['batch_number', 'expiry_date']`.
- **IMG-16 (Stronger rotation (-12 degrees))** — Missed/Partial: `medicine_name, batch_number, manufacturing_date`. Extracted: Name=`Pitor`, Batch=`None`, MFG=`2026-09-01`, EXP=`2027-09-30`. Uncertain flags: `['manufacturing_date', 'expiry_date']`.
- **IMG-20 (Ambiguous numeric date (01/05/2024) + dark shadow)** — Missed/Partial: `manufacturing_date`. Extracted: Name=`Zantac`, Batch=`ZNT-455`, MFG=`None`, EXP=`2024-05-01`. Uncertain flags: `[]`.
