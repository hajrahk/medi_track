# MediTrack — Windows Installation & Setup Guide

## 1. Prerequisites
- **Windows 10 / 11**
- **Python 3.12** (`C:\Program Files\Python312\python.exe`)
- **Microsoft SQL Server Express** (`localhost\SQLEXPRESS`, running)
- **ODBC Driver 18 for SQL Server** (or Driver 17)
- **Tesseract OCR** (required for live OCR text extraction):
  Run in an **Administrator PowerShell**:
  ```powershell
  winget install --id UB-Mannheim.TesseractOCR -e
  ```
  Verify installation:
  ```powershell
  & "C:\Program Files\Tesseract-OCR\tesseract.exe" --version
  ```

---

## 2. Project Setup
1. Open PowerShell in the project folder:
   ```powershell
   cd c:\Users\OCS\Desktop\smart_pharmacy\MediTrack
   ```
2. Create and activate the virtual environment:
   ```powershell
   & "C:\Program Files\Python312\python.exe" -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```
3. Install dependencies:
   ```powershell
   pip install -r requirements.txt
   ```
4. Configure environment variables:
   Copy `.env.example` to `.env` and update `SECRET_KEY`, `DB_SERVER`, `DB_DRIVER`, `TESSERACT_CMD`, and initial credentials. **Never commit `.env` to Git.**

---

## 3. Initialize the SQL Server Database
Run the idempotent bootstrap script to create `MediTrackDB`, apply all 15 tables, 9 indexes, 5 views, 4 stored procedures, 2 triggers, default accounts, and realistic sample data:
```powershell
.\.venv\Scripts\python.exe scripts\init_db.py
```

Default seeded accounts (change passwords in production):
- **Admin**: `admin` / `Admin@12345`
- **Pharmacist**: `pharmacist` / `Pharma@12345`

---

## 4. Generate Synthetic Sample Labels (Optional)
```powershell
.\.venv\Scripts\python.exe scripts\generate_sample_labels.py
```
This creates 5 test packaging PNGs and `ground_truth.json` inside `MediTrack\sample_images\`.

---

## 5. Run Automated Tests
```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

---

## 6. Start the Application
```powershell
.\.venv\Scripts\python.exe app.py
```
Open `http://127.0.0.1:5000` in your browser.
