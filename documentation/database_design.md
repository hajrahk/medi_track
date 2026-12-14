# MediTrack — Database Design (`MediTrackDB`)

## 1. Entity-Relationship Diagram

```mermaid
erDiagram
    Roles ||--o{ Users : assigns
    Categories ||--o{ Medicines : classifies
    Manufacturers ||--o{ Medicines : manufactures
    Medicines ||--o{ Batches : has
    Suppliers ||--o{ Batches : supplies
    Batches ||--|| Inventory : tracks
    Batches ||--o{ StockTransactions : records
    Users ||--o{ StockTransactions : performs
    Users ||--o{ MedicineImages : uploads
    Medicines ||--o{ MedicineImages : references
    Batches ||--o{ MedicineImages : references
    MedicineImages ||--o{ OCRResults : produces
    Users ||--o{ OCRResults : verifies
    Users ||--o{ MedicineRecalls : creates
    MedicineRecalls ||--o{ RecallBatches : includes
    Batches ||--o{ RecallBatches : affected_by
    Users ||--o{ AuditLogs : logs
```

---

## 2. Normalized Tables (`database/schema.sql`)
1. **`Roles`** — Role definitions (`Admin`, `Pharmacist`).
2. **`Users`** — Accounts with Werkzeug password hashes (`PasswordHash`), `RoleID`, `IsActive`.
3. **`Categories`** — Medicine therapeutic categories.
4. **`Manufacturers`** — Pharmaceutical manufacturers.
5. **`Suppliers`** — Stock distributors/wholesalers.
6. **`Medicines`** — General catalogue (separated from batch/expiry data); `UNIQUE (MedicineName, Strength, DosageForm)`.
7. **`Batches`** — Batch-specific `BatchNumber`, `ManufacturingDate`, `ExpiryDate`, `OriginalExpiryText`, supplier, pricing, `BatchStatus`; `UNIQUE (MedicineID, BatchNumber)` and `CHECK (ManufacturingDate IS NULL OR ManufacturingDate <= ExpiryDate)`.
8. **`Inventory`** — One-to-one with `Batches` (`UNIQUE BatchID`), `QuantityReceived`, `AvailableQuantity`, `ReorderLevel`; `CHECK` constraints enforce non-negative quantities.
9. **`MedicineImages`** — Preserves `OriginalImagePath` and `ProcessedImagePath` with nullable `MedicineID`/`BatchID` until verified.
10. **`OCRResults`** — Preserves raw OCR text, extracted fields, confidence, and `VerificationStatus` (`Pending`, `Verified`, `Rejected`) separately from confirmed inventory.
11. **`StockTransactions`** — Complete movement ledger (`Stock Received`, `Stock Issued`, `Stock Adjustment`, `Stock Returned`, `Stock Quarantined`).
12. **`MedicineRecalls`** — Recall headers (`Active`, `Resolved`, `Cancelled`).
13. **`RecallBatches`** — Many-to-many junction table with composite primary key `(RecallID, BatchID)`.
14. **`AuditLogs`** — Traceability log for stock movements, OCR verifications, recalls, user changes, and settings updates.
15. **`SystemSettings`** — Key-value store for configurable thresholds (`EXPIRY_CRITICAL_DAYS`, `EXPIRY_NEAR_DAYS`).

---

## 3. Advanced SQL Objects
- **Views (`database/views.sql`)**:
  - `vw_BatchInventoryDetails`: Joins 6 tables + `SystemSettings` CTE + recall `EXISTS` subquery to compute `DaysRemaining` and `ExpiryStatus` dynamically.
  - `vw_ExpiryAlerts`: Filtered alert list with `DaysPastExpiry`.
  - `vw_FEFOEligibleBatches`: Strictly eligible batches (`Active`, not expired, not recalled, `AvailableQuantity > 0`).
  - `vw_MedicineStockSummary`: `GROUP BY` with `COUNT`, `SUM`, and `MIN` aggregates.
  - `vw_LowStockMedicines`: `GROUP BY ... HAVING` query flagging low-stock medicines.
- **Stored Procedures (`database/procedures.sql`)**:
  - `sp_ReceiveStock`, `sp_AdjustStock`, `sp_IssueStockFEFO` (multi-batch FEFO allocation with `UPDLOCK, HOLDLOCK` and `TRY/CATCH` rollback), `sp_GetExpiryReport`.
- **Triggers (`database/triggers.sql`)**:
  - `trg_Inventory_UpdateTimestamp`, `trg_RecallBatches_MarkRecalled`.
- **Indexes (`database/indexes.sql`)**:
  - 9 non-clustered indexes covering medicine search, FEFO ordering `(MedicineID, BatchStatus, ExpiryDate)`, expiry monitoring, stock ledger, OCR status, and audit logs.
