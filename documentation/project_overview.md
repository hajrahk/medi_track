# MediTrack — Project Overview & System Architecture

## 1. Overview
**MediTrack** (Smart Medicine Identification and Expiry Monitoring System) is a web-based pharmacy inventory management application that combines **Digital Image Processing (OpenCV)**, **Optical Character Recognition (Tesseract / pytesseract)**, and **Advanced Relational Database Management (Microsoft SQL Server)** to reduce manual data entry, prevent expired or recalled stock from being dispensed, and enforce **FEFO (First Expiry, First Out)** stock issuance.

> **Important Safety Disclaimer**: OCR extraction is a data-entry assistance tool. Every OCR result requires mandatory human verification before entering confirmed inventory, and OCR identification never proves that a medicine is genuine, safe, or suitable for consumption.

---

## 2. Three-Layer System Architecture

```mermaid
flowchart TD
    subgraph Presentation["Layer 1: Presentation Layer (HTML5, Bootstrap 5, Chart.js, JS)"]
        UI1["Login & Role Navigation"]
        UI2["Dashboard & Charts"]
        UI3["Scan Medicine & OCR Verification"]
        UI4["Medicines, Batches & Inventory"]
        UI5["Expiry Alerts, FEFO & Recalls"]
        UI6["Reports, Users & Settings"]
    end

    subgraph Application["Layer 2: Application Layer (Python 3.12 + Flask)"]
        Routes["Flask Blueprints (routes/)"]
        Services["Business Services (services/)"]
        DIP["OpenCV DIP Pipeline (image_processing/)"]
        OCR["Tesseract OCR + Regex Parser + Date Validator"]
    end

    subgraph Database["Layer 3: Database Layer (Microsoft SQL Server - MediTrackDB)"]
        Tables["14 Core Normalized Tables + SystemSettings"]
        Views["5 Dynamic SQL Views"]
        Procs["4 Transactional Stored Procedures"]
        Triggers["2 Triggers + 9 Indexes"]
    end

    Presentation --> Routes
    Routes --> Services
    Routes --> DIP
    DIP --> OCR
    OCR --> Services
    Services --> Database
```

---

## 3. End-to-End Data Flow Diagram

```mermaid
flowchart LR
    A["Pharmacist Uploads / Captures Packaging Photo"] --> B["Validate & Save Original Image"]
    B --> C["OpenCV Preprocessing (Resize, Gray, Denoise, CLAHE, Threshold, Morphology, Contours)"]
    C --> D["Tesseract OCR (image_to_data + Confidence)"]
    D --> E["Regex & Context Parser + Date Normalizer"]
    E --> F["Save Pending OCRResults"]
    F --> G["Human Verification Screen"]
    G -- "Reject" --> H["Mark Rejected & Rescan"]
    G -- "Approve" --> I["Atomic DB Transaction: Reuse/Create Medicine -> Create Batch -> Create Inventory -> Log Transaction & Audit"]
    I --> J["Dynamic Expiry Monitoring (Expired / Critical / Near / Normal)"]
    I --> K["FEFO Stock Issuance (Excludes Expired & Recalled)"]
    I --> L["Dashboard Charts & CSV/Excel Reports"]
```

---

## 4. Core Capabilities
- **Digital Image Processing**: Aspect-ratio resize, grayscale conversion, Gaussian/Median denoising, CLAHE / Histogram Equalization, Otsu / Adaptive / Global thresholding, morphological operations, and Canny + Contour text-region segmentation with selectable profiles.
- **OCR & Date Normalization**: Word-level confidence capture via `pytesseract.image_to_data()`, context-aware label matching (`EXP`, `USE BEFORE`, `MFG`, `MFD`, `BATCH`, `LOT NO`), explicit month/year normalization rules (end-of-month for expiry, start-of-month for manufacturing), and ambiguity flagging.
- **Human-in-the-Loop Verification**: Side-by-side original and processed image comparison, existing medicine auto-matching to prevent duplicate catalogue entries, and duplicate batch prevention.
- **Relational Inventory & FEFO**: Strict separation of `Medicines` and `Batches`, transactional stored procedures (`sp_ReceiveStock`, `sp_AdjustStock`, `sp_IssueStockFEFO`), multi-batch FEFO allocation, recall quarantine, dynamic expiry alerts, Chart.js analytics, CSV/Excel exports, and full audit logging.
