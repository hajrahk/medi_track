/* ============================================================================
   MediTrackDB - Views (Joins, Subqueries, Aggregates, Dynamic Expiry & FEFO)
   ============================================================================ */

-- 1. Complete batch + medicine + inventory view with dynamic expiry status
CREATE OR ALTER VIEW dbo.vw_BatchInventoryDetails AS
WITH Thresholds AS (
    SELECT
        ISNULL((SELECT TRY_CAST(SettingValue AS INT) FROM dbo.SystemSettings WHERE SettingKey = 'EXPIRY_CRITICAL_DAYS'), 30) AS CriticalDays,
        ISNULL((SELECT TRY_CAST(SettingValue AS INT) FROM dbo.SystemSettings WHERE SettingKey = 'EXPIRY_NEAR_DAYS'), 90) AS NearDays
)
SELECT
    b.BatchID,
    b.MedicineID,
    m.MedicineName,
    m.GenericName,
    m.Strength,
    m.DosageForm,
    m.PackSize,
    c.CategoryID,
    c.CategoryName,
    mf.ManufacturerID,
    mf.ManufacturerName,
    b.BatchNumber,
    b.ManufacturingDate,
    b.ExpiryDate,
    b.OriginalExpiryText,
    b.ReceivedDate,
    s.SupplierID,
    s.SupplierName,
    b.PurchasePrice,
    b.SellingPrice,
    b.BatchStatus,
    ISNULL(i.QuantityReceived, 0)  AS QuantityReceived,
    ISNULL(i.AvailableQuantity, 0) AS AvailableQuantity,
    ISNULL(i.ReorderLevel, 20)     AS ReorderLevel,
    i.LastUpdated,
    DATEDIFF(DAY, CAST(GETDATE() AS DATE), b.ExpiryDate) AS DaysRemaining,
    CASE
        WHEN b.ExpiryDate < CAST(GETDATE() AS DATE) THEN 'Expired'
        WHEN DATEDIFF(DAY, CAST(GETDATE() AS DATE), b.ExpiryDate) <= t.CriticalDays THEN 'Critical'
        WHEN DATEDIFF(DAY, CAST(GETDATE() AS DATE), b.ExpiryDate) <= t.NearDays THEN 'Near Expiry'
        ELSE 'Normal'
    END AS ExpiryStatus,
    CASE
        WHEN EXISTS (
            SELECT 1
            FROM dbo.RecallBatches rb
            INNER JOIN dbo.MedicineRecalls mr ON mr.RecallID = rb.RecallID
            WHERE rb.BatchID = b.BatchID AND mr.RecallStatus = 'Active'
        ) THEN CAST(1 AS BIT)
        ELSE CAST(0 AS BIT)
    END AS IsRecalled
FROM dbo.Batches b
INNER JOIN dbo.Medicines m       ON m.MedicineID = b.MedicineID
INNER JOIN dbo.Categories c      ON c.CategoryID = m.CategoryID
INNER JOIN dbo.Manufacturers mf  ON mf.ManufacturerID = m.ManufacturerID
LEFT  JOIN dbo.Suppliers s       ON s.SupplierID = b.SupplierID
LEFT  JOIN dbo.Inventory i       ON i.BatchID = b.BatchID
CROSS JOIN Thresholds t;
GO

-- 2. Expiry alerts view (Expired, Critical, Near Expiry)
CREATE OR ALTER VIEW dbo.vw_ExpiryAlerts AS
SELECT
    BatchID,
    MedicineID,
    MedicineName,
    Strength,
    DosageForm,
    CategoryName,
    BatchNumber,
    ExpiryDate,
    OriginalExpiryText,
    BatchStatus,
    AvailableQuantity,
    DaysRemaining,
    CASE WHEN DaysRemaining < 0 THEN ABS(DaysRemaining) ELSE 0 END AS DaysPastExpiry,
    ExpiryStatus,
    IsRecalled
FROM dbo.vw_BatchInventoryDetails
WHERE ExpiryStatus IN ('Expired', 'Critical', 'Near Expiry')
  AND (AvailableQuantity > 0 OR ExpiryStatus = 'Expired');
GO

-- 3. FEFO-eligible batches only (Active, not expired, not recalled/quarantined, stock > 0)
CREATE OR ALTER VIEW dbo.vw_FEFOEligibleBatches AS
SELECT
    BatchID,
    MedicineID,
    MedicineName,
    Strength,
    DosageForm,
    BatchNumber,
    ExpiryDate,
    OriginalExpiryText,
    AvailableQuantity,
    SellingPrice,
    DaysRemaining,
    ExpiryStatus
FROM dbo.vw_BatchInventoryDetails
WHERE BatchStatus = 'Active'
  AND IsRecalled = 0
  AND ExpiryDate >= CAST(GETDATE() AS DATE)
  AND AvailableQuantity > 0;
GO

-- 4. Medicine-level aggregated stock summary (GROUP BY + Aggregates)
CREATE OR ALTER VIEW dbo.vw_MedicineStockSummary AS
SELECT
    m.MedicineID,
    m.MedicineName,
    m.GenericName,
    m.Strength,
    m.DosageForm,
    m.PackSize,
    c.CategoryName,
    mf.ManufacturerName,
    m.IsActive,
    COUNT(b.BatchID) AS TotalBatches,
    ISNULL(SUM(i.AvailableQuantity), 0) AS TotalAvailableStock,
    ISNULL(SUM(CASE
        WHEN b.BatchStatus = 'Active' AND b.ExpiryDate >= CAST(GETDATE() AS DATE)
        THEN i.AvailableQuantity ELSE 0 END), 0) AS EligibleStock,
    MIN(CASE
        WHEN b.BatchStatus = 'Active' AND b.ExpiryDate >= CAST(GETDATE() AS DATE) AND ISNULL(i.AvailableQuantity, 0) > 0
        THEN b.ExpiryDate ELSE NULL END) AS EarliestEligibleExpiry,
    ISNULL(MAX(i.ReorderLevel), 20) AS ReorderLevel
FROM dbo.Medicines m
INNER JOIN dbo.Categories c      ON c.CategoryID = m.CategoryID
INNER JOIN dbo.Manufacturers mf  ON mf.ManufacturerID = m.ManufacturerID
LEFT  JOIN dbo.Batches b         ON b.MedicineID = m.MedicineID
LEFT  JOIN dbo.Inventory i       ON i.BatchID = b.BatchID
GROUP BY
    m.MedicineID, m.MedicineName, m.GenericName, m.Strength, m.DosageForm,
    m.PackSize, c.CategoryName, mf.ManufacturerName, m.IsActive;
GO

-- 5. Low-stock medicines (demonstrates GROUP BY + HAVING)
CREATE OR ALTER VIEW dbo.vw_LowStockMedicines AS
SELECT
    m.MedicineID,
    m.MedicineName,
    m.Strength,
    c.CategoryName,
    ISNULL(SUM(CASE
        WHEN b.BatchStatus = 'Active' AND b.ExpiryDate >= CAST(GETDATE() AS DATE)
        THEN i.AvailableQuantity ELSE 0 END), 0) AS EligibleStock,
    ISNULL(MAX(i.ReorderLevel), 20) AS ReorderLevel
FROM dbo.Medicines m
INNER JOIN dbo.Categories c ON c.CategoryID = m.CategoryID
LEFT  JOIN dbo.Batches b    ON b.MedicineID = m.MedicineID
LEFT  JOIN dbo.Inventory i  ON i.BatchID = b.BatchID
WHERE m.IsActive = 1
GROUP BY m.MedicineID, m.MedicineName, m.Strength, c.CategoryName
HAVING ISNULL(SUM(CASE
        WHEN b.BatchStatus = 'Active' AND b.ExpiryDate >= CAST(GETDATE() AS DATE)
        THEN i.AvailableQuantity ELSE 0 END), 0) <= ISNULL(MAX(i.ReorderLevel), 20);
GO
