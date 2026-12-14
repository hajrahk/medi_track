# MediTrack — Smart Medicine Identification and Expiry Monitoring System

A web-based pharmacy inventory management system combining **Digital Image Processing (OpenCV)**, **Optical Character Recognition (Tesseract / pytesseract)**, **Microsoft SQL Server (`MediTrackDB`)**, **Dynamic Expiry Monitoring**, and **FEFO (First Expiry, First Out) Stock Issuance**.

---

## Key Features

- **Digital Image Processing (OpenCV)**: Aspect-ratio resizing, grayscale conversion, Gaussian/Median denoising, CLAHE & Histogram Equalization, Otsu/Adaptive/Global thresholding, morphological operations, Top-Hat/Black-Hat ROI detection, and `cv2.minAreaRect()` angle deskewing.
- **Dual Independent OCR Pipelines (Tesseract)**:
  - **Medicine Name Pipeline** (`extract_medicine_name`): Full-image + prominent deskewed title regions + product/variant/strength parsing + advisory fuzzy catalogue matching.
  - **Batch & Expiry Pipeline** (`run_multi_pass_ocr`): 7-variant ROI preprocessing across multiple PSM modes with domain-relevance scoring and barcode rejection.
  - **Date Normalization**: Supports `MAY24`, `MAY 24`, `05/2024`, `05-2024`, `2024-05`, `01/05/2024`, `01 MAY 2024`, `MAY 2028` while preserving exact printed text and applying a documented end-of-month rule for month-year expiry dates.
- **Human-in-the-Loop OCR Verification & Debug Mode**: Side-by-side original, Medicine-Name crop, LOT/EXP crop, interactive drag-to-crop manual ROI selection, per-field confidence badges, and an 8-stage OCR Debug & Evaluation view (`/scan/debug/<id>`).
- **Relational SQL Server Inventory (`MediTrackDB`)**: 15 normalized tables, 5 dynamic views, 4 transactional stored procedures, 2 triggers, and 9 indexes.
- **Expiry Alerts, Multi-Batch FEFO & Recalls**: Dynamically classifies batches as `Expired`, `Critical`, `Near Expiry`, or `Normal`; enforces FEFO issuance while strictly blocking expired, recalled, and quarantined batches.
- **Dashboard Analytics, Reports & RBAC**: Live Chart.js dashboard, 8 filterable reports with CSV & Excel (`.xlsx`) export, Admin/Pharmacist role-based access control, CSRF protection, and full `AuditLogs`.

---

## Quick Start (Windows)

```powershell
# 1. Create & activate Python 3.12 virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. Install dependencies
pip install -r requirements.txt

# 3. Configure environment variables
copy .env.example .env
# Edit .env with your SQL Server instance, SECRET_KEY, and Tesseract path

# 4. Initialize SQL Server database (MediTrackDB + views, procedures, triggers, sample data)
python scripts\init_db.py

# 5. Run automated tests (59 tests)
pytest -v

# 6. Start the Flask application
python app.py
```

Open **http://127.0.0.1:5000** in your browser.

---

## Documentation
- [Project Overview & Architecture](documentation/project_overview.md)
- [Database Design & ER Diagram](documentation/database_design.md)
- [Windows Installation Guide](documentation/installation_guide.md)
- [User Manual](documentation/user_manual.md)
- [20-Image Empirical OCR Evaluation Report](documentation/ocr_evaluation_report.md)
- [Independent Medicine-Name OCR Evaluation Report](documentation/medicine_name_evaluation_report.md)
