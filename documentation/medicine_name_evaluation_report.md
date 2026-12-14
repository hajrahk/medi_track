# MediTrack — Independent Medicine-Name OCR Evaluation Report

## 1. Dataset Composition (20 Independent Medicine Products)
- **Real Photographed Packaging**: **1** (`MN-01`: uploaded Excedrin Extra Strength 3D box photo)
- **Synthetic Test Labels (Independent Medicines)**: **19** (`MN-02` through `MN-20`, each a distinct medicine name across varied typography, colors, dark/light backgrounds, low light, blur, small font, and ±7° to -12° angles)
- **No repeated transformations of the same image** are counted as separate samples.

## 2. Measured Accuracy Summary

| Subset | Exact Match | Normalized Match |
|---|---|---|
| **Real Photographed Images** | 1/1 (100.0%) | 1/1 (100.0%) |
| **Synthetic Test Labels (19 distinct medicines)** | 19/19 (100.0%) | 19/19 (100.0%) |
| **Combined (20 independent images)** | 20/20 (100.0%) | 20/20 (100.0%) |

## 3. Per-Image Results

| ID | Source Type | Condition | Ground Truth | OCR Candidate | Variant | Exact | Norm | Conf | Failure / Notes |
|---|---|---|---|---|---|:-:|:-:|---:|---|
| MN-01 | Real Photograph | Angled 3D box, stylized font, barcode + LOT/EXP | Excedrin | Excedrin | Extra | ✅ | ✅ | 64.0% |  |
| MN-02 | Synthetic Test Label | Large bold dark-on-white | Panadol | Panadol | Extra | ✅ | ✅ | 96.0% |  |
| MN-03 | Synthetic Test Label | Colored blue title on cream | Augmentin | Augmentin | — | ✅ | ✅ | 96.0% |  |
| MN-04 | Synthetic Test Label | Colored magenta title | Brufen | Brufen | — | ✅ | ✅ | 91.0% |  |
| MN-05 | Synthetic Test Label | Serif font title | Risek | Risek | — | ✅ | ✅ | 92.0% |  |
| MN-06 | Synthetic Test Label | Light-on-dark green packaging | Azomax | Azomax | — | ✅ | ✅ | 91.0% |  |
| MN-07 | Synthetic Test Label | Light-on-dark navy packaging | Surbex | Surbex | — | ✅ | ✅ | 91.0% |  |
| MN-08 | Synthetic Test Label | Small product name (26px) | Rigix | Rigix | — | ✅ | ✅ | 90.0% |  |
| MN-09 | Synthetic Test Label | Angled packaging (+7 deg) | Disprin | Disprin | — | ✅ | ✅ | 91.0% |  |
| MN-10 | Synthetic Test Label | Angled packaging (-8 deg) | Calpol | Calpol | — | ✅ | ✅ | 90.0% |  |
| MN-11 | Synthetic Test Label | Low-light photograph | Ponstan | Ponstan | Forte | ✅ | ✅ | 92.0% |  |
| MN-12 | Synthetic Test Label | Low-light + dark background | Flagyl | Flagyl | — | ✅ | ✅ | 91.0% |  |
| MN-13 | Synthetic Test Label | Stylized italic title | Arinac | Arinac | Forte | ✅ | ✅ | 92.0% |  |
| MN-14 | Synthetic Test Label | Multi-line product title + variant | Voltral | Voltral | Extra Strength | ✅ | ✅ | 92.0% |  |
| MN-15 | Synthetic Test Label | Slight blur (radius 1.4) | Norvasc | Norvasc | — | ✅ | ✅ | 96.0% |  |
| MN-16 | Synthetic Test Label | Colored green on pale yellow | Lipitor | Lipitor | — | ✅ | ✅ | 95.0% |  |
| MN-17 | Synthetic Test Label | Long product name | Glucophage | Glucophage | — | ✅ | ✅ | 96.0% |  |
| MN-18 | Synthetic Test Label | Dark red background, white text | Concor | Concor | — | ✅ | ✅ | 91.0% |  |
| MN-19 | Synthetic Test Label | Two-line title with generic below | Motilium | Motilium | — | ✅ | ✅ | 96.0% |  |
| MN-20 | Synthetic Test Label | Steeper angle (-12 deg) + blur | Zantac | Zantac | — | ✅ | ✅ | 93.0% |  |
