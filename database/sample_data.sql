/* ============================================================================
   MediTrackDB - Realistic Sample Data (Idempotent)
   Dates are relative to GETDATE() so Expired, Critical (<=30d), Near Expiry
   (<=90d), and Normal (>90d) batches are always present for testing & demo.
   ============================================================================ */

-- System Settings
IF NOT EXISTS (SELECT 1 FROM dbo.SystemSettings WHERE SettingKey = 'EXPIRY_CRITICAL_DAYS')
    INSERT INTO dbo.SystemSettings (SettingKey, SettingValue, Description)
    VALUES ('EXPIRY_CRITICAL_DAYS', '30', 'Days threshold for Critical expiry alerts');

IF NOT EXISTS (SELECT 1 FROM dbo.SystemSettings WHERE SettingKey = 'EXPIRY_NEAR_DAYS')
    INSERT INTO dbo.SystemSettings (SettingKey, SettingValue, Description)
    VALUES ('EXPIRY_NEAR_DAYS', '90', 'Days threshold for Near Expiry alerts');
GO

-- Categories
DECLARE @Categories TABLE (CategoryName NVARCHAR(100), Description NVARCHAR(255));
INSERT INTO @Categories VALUES
    ('Pain Relief', 'Analgesics and antipyretics'),
    ('Antibiotics', 'Antibacterial prescription medicines'),
    ('Vitamins', 'Multivitamins and mineral supplements'),
    ('Antiallergic', 'Antihistamines and allergy relief'),
    ('Digestive Health', 'Antacids, PPIs, and gastrointestinal care'),
    ('Cardiovascular', 'Blood pressure and heart care medicines');

INSERT INTO dbo.Categories (CategoryName, Description)
SELECT c.CategoryName, c.Description
FROM @Categories c
WHERE NOT EXISTS (SELECT 1 FROM dbo.Categories existing WHERE existing.CategoryName = c.CategoryName);
GO

-- Manufacturers
DECLARE @Manufacturers TABLE (Name NVARCHAR(150), Contact NVARCHAR(150), Addr NVARCHAR(255));
INSERT INTO @Manufacturers VALUES
    ('GSK Pakistan', '+92-21-111-475-725', '35 Dockyard Road, West Wharf, Karachi'),
    ('Abbott Laboratories', '+92-21-111-222-688', 'Opposite Radio Pakistan, Landhi, Karachi'),
    ('Getz Pharma', '+92-21-38636363', '29-30/27 Korangi Industrial Area, Karachi'),
    ('Sami Pharmaceuticals', '+92-21-34533410', 'F-95 SITE, Karachi'),
    ('Martin Dow', '+92-21-35060540', 'Plot 37, Sector 19, Korangi Industrial Area, Karachi');

INSERT INTO dbo.Manufacturers (ManufacturerName, ContactInformation, Address)
SELECT m.Name, m.Contact, m.Addr
FROM @Manufacturers m
WHERE NOT EXISTS (SELECT 1 FROM dbo.Manufacturers existing WHERE existing.ManufacturerName = m.Name);
GO

-- Suppliers
DECLARE @Suppliers TABLE (Name NVARCHAR(150), Phone NVARCHAR(50), Email NVARCHAR(150), Addr NVARCHAR(255));
INSERT INTO @Suppliers VALUES
    ('MedLine Distributors', '+92-42-35761200', 'orders@medline.example.com', 'Gulberg III, Lahore'),
    ('HealthFirst Pharma Supply', '+92-51-2824410', 'supply@healthfirst.example.com', 'Blue Area, Islamabad'),
    ('National Medicos Wholesale', '+92-21-32219980', 'sales@nationalmedicos.example.com', 'Medicine Market, Karachi');

INSERT INTO dbo.Suppliers (SupplierName, ContactNumber, Email, Address)
SELECT s.Name, s.Phone, s.Email, s.Addr
FROM @Suppliers s
WHERE NOT EXISTS (SELECT 1 FROM dbo.Suppliers existing WHERE existing.SupplierName = s.Name);
GO

-- Medicines (only insert if Medicines table is empty to keep idempotency clean)
IF NOT EXISTS (SELECT 1 FROM dbo.Medicines)
BEGIN
    DECLARE @CatPain INT = (SELECT CategoryID FROM dbo.Categories WHERE CategoryName = 'Pain Relief');
    DECLARE @CatAbx  INT = (SELECT CategoryID FROM dbo.Categories WHERE CategoryName = 'Antibiotics');
    DECLARE @CatVit  INT = (SELECT CategoryID FROM dbo.Categories WHERE CategoryName = 'Vitamins');
    DECLARE @CatAll  INT = (SELECT CategoryID FROM dbo.Categories WHERE CategoryName = 'Antiallergic');
    DECLARE @CatDig  INT = (SELECT CategoryID FROM dbo.Categories WHERE CategoryName = 'Digestive Health');

    DECLARE @MfgGSK    INT = (SELECT ManufacturerID FROM dbo.Manufacturers WHERE ManufacturerName = 'GSK Pakistan');
    DECLARE @MfgAbbott INT = (SELECT ManufacturerID FROM dbo.Manufacturers WHERE ManufacturerName = 'Abbott Laboratories');
    DECLARE @MfgGetz   INT = (SELECT ManufacturerID FROM dbo.Manufacturers WHERE ManufacturerName = 'Getz Pharma');
    DECLARE @MfgSami   INT = (SELECT ManufacturerID FROM dbo.Manufacturers WHERE ManufacturerName = 'Sami Pharmaceuticals');
    DECLARE @MfgMartin INT = (SELECT ManufacturerID FROM dbo.Manufacturers WHERE ManufacturerName = 'Martin Dow');

    INSERT INTO dbo.Medicines
        (MedicineName, GenericName, Strength, DosageForm, PackSize, CategoryID, ManufacturerID, Description)
    VALUES
        ('Panadol Extra', 'Paracetamol + Caffeine', '500mg/65mg', 'Tablet', '100 Tablets', @CatPain, @MfgGSK, 'Fast relief for headache, fever, and body aches'),
        ('Augmentin', 'Amoxicillin + Clavulanic Acid', '625mg', 'Tablet', '12 Tablets', @CatAbx, @MfgGSK, 'Broad-spectrum antibiotic'),
        ('Brufen', 'Ibuprofen', '400mg', 'Tablet', '30 Tablets', @CatPain, @MfgAbbott, 'NSAID for pain and inflammation'),
        ('Surbex Z', 'Vitamin B-Complex + C + Zinc', '500mg', 'Tablet', '30 Tablets', @CatVit, @MfgAbbott, 'Daily multivitamin and zinc supplement'),
        ('Risek', 'Omeprazole', '20mg', 'Capsule', '14 Capsules', @CatDig, @MfgGetz, 'Proton pump inhibitor for acid reflux'),
        ('Rigix', 'Cetirizine Dihydrochloride', '10mg', 'Tablet', '30 Tablets', @CatAll, @MfgSami, 'Non-drowsy allergy relief'),
        ('Azomax', 'Azithromycin', '500mg', 'Capsule', '6 Capsules', @CatAbx, @MfgSami, 'Macrolide antibiotic'),
        ('Disprin', 'Aspirin', '300mg', 'Dispersible Tablet', '100 Tablets', @CatPain, @MfgMartin, 'Soluble analgesic tablet');
END
GO

-- Batches, Inventory, StockTransactions, and a Sample Recall (only if Batches is empty)
IF NOT EXISTS (SELECT 1 FROM dbo.Batches)
BEGIN
    DECLARE @Today DATE = CAST(GETDATE() AS DATE);
    DECLARE @AdminID INT = (SELECT TOP 1 UserID FROM dbo.Users ORDER BY UserID);
    DECLARE @Sup1 INT = (SELECT SupplierID FROM dbo.Suppliers WHERE SupplierName = 'MedLine Distributors');
    DECLARE @Sup2 INT = (SELECT SupplierID FROM dbo.Suppliers WHERE SupplierName = 'HealthFirst Pharma Supply');
    DECLARE @Sup3 INT = (SELECT SupplierID FROM dbo.Suppliers WHERE SupplierName = 'National Medicos Wholesale');

    DECLARE @MedPanadol   INT = (SELECT MedicineID FROM dbo.Medicines WHERE MedicineName = 'Panadol Extra');
    DECLARE @MedAugmentin INT = (SELECT MedicineID FROM dbo.Medicines WHERE MedicineName = 'Augmentin');
    DECLARE @MedBrufen    INT = (SELECT MedicineID FROM dbo.Medicines WHERE MedicineName = 'Brufen');
    DECLARE @MedSurbex    INT = (SELECT MedicineID FROM dbo.Medicines WHERE MedicineName = 'Surbex Z');
    DECLARE @MedRisek     INT = (SELECT MedicineID FROM dbo.Medicines WHERE MedicineName = 'Risek');
    DECLARE @MedRigix     INT = (SELECT MedicineID FROM dbo.Medicines WHERE MedicineName = 'Rigix');
    DECLARE @MedAzomax    INT = (SELECT MedicineID FROM dbo.Medicines WHERE MedicineName = 'Azomax');
    DECLARE @MedDisprin   INT = (SELECT MedicineID FROM dbo.Medicines WHERE MedicineName = 'Disprin');

    -- Multiple batches for Panadol Extra (great for FEFO testing: Expired, Critical, Near Expiry, Normal)
    INSERT INTO dbo.Batches (MedicineID, BatchNumber, ManufacturingDate, ExpiryDate, OriginalExpiryText, ReceivedDate, SupplierID, PurchasePrice, SellingPrice, BatchStatus)
    VALUES
        (@MedPanadol, 'PAN-2401', DATEADD(MONTH, -26, @Today), DATEADD(DAY, -15, @Today), FORMAT(DATEADD(DAY, -15, @Today), 'MM/yyyy'), DATEADD(MONTH, -18, @Today), @Sup1, 210.00, 260.00, 'Expired'),
        (@MedPanadol, 'PAN-2502', DATEADD(MONTH, -22, @Today), DATEADD(DAY, 18, @Today),  FORMAT(DATEADD(DAY, 18, @Today), 'MM/yyyy'),  DATEADD(MONTH, -12, @Today), @Sup1, 215.00, 265.00, 'Active'),
        (@MedPanadol, 'PAN-2508', DATEADD(MONTH, -16, @Today), DATEADD(DAY, 65, @Today),  FORMAT(DATEADD(DAY, 65, @Today), 'MM/yyyy'),  DATEADD(MONTH, -6, @Today),  @Sup2, 220.00, 270.00, 'Active'),
        (@MedPanadol, 'PAN-2603', DATEADD(MONTH, -5, @Today),  DATEADD(DAY, 320, @Today), FORMAT(DATEADD(DAY, 320, @Today), 'MM/yyyy'), DATEADD(MONTH, -2, @Today),  @Sup1, 225.00, 275.00, 'Active'),

        -- Augmentin (2 batches: Critical + Normal)
        (@MedAugmentin, 'AUG-881', DATEADD(MONTH, -20, @Today), DATEADD(DAY, 22, @Today),  FORMAT(DATEADD(DAY, 22, @Today), 'MM/yyyy'),  DATEADD(MONTH, -10, @Today), @Sup2, 340.00, 420.00, 'Active'),
        (@MedAugmentin, 'AUG-945', DATEADD(MONTH, -4, @Today),  DATEADD(DAY, 280, @Today), FORMAT(DATEADD(DAY, 280, @Today), 'MM/yyyy'), DATEADD(MONTH, -1, @Today),  @Sup2, 355.00, 435.00, 'Active'),

        -- Brufen (Expired + Normal)
        (@MedBrufen, 'BRU-110', DATEADD(MONTH, -28, @Today), DATEADD(DAY, -40, @Today), FORMAT(DATEADD(DAY, -40, @Today), 'MM/yyyy'), DATEADD(MONTH, -20, @Today), @Sup3, 120.00, 155.00, 'Expired'),
        (@MedBrufen, 'BRU-402', DATEADD(MONTH, -6, @Today),  DATEADD(DAY, 210, @Today), FORMAT(DATEADD(DAY, 210, @Today), 'MM/yyyy'), DATEADD(MONTH, -3, @Today),  @Sup3, 125.00, 160.00, 'Active'),

        -- Surbex Z (Normal)
        (@MedSurbex, 'SRB-701', DATEADD(MONTH, -3, @Today), DATEADD(DAY, 410, @Today), FORMAT(DATEADD(DAY, 410, @Today), 'MM/yyyy'), DATEADD(MONTH, -1, @Today), @Sup1, 480.00, 590.00, 'Active'),

        -- Risek (Near Expiry + Normal)
        (@MedRisek, 'RSK-310', DATEADD(MONTH, -18, @Today), DATEADD(DAY, 55, @Today),  FORMAT(DATEADD(DAY, 55, @Today), 'MM/yyyy'),  DATEADD(MONTH, -8, @Today), @Sup2, 260.00, 325.00, 'Active'),
        (@MedRisek, 'RSK-512', DATEADD(MONTH, -4, @Today),  DATEADD(DAY, 300, @Today), FORMAT(DATEADD(DAY, 300, @Today), 'MM/yyyy'), DATEADD(MONTH, -1, @Today), @Sup2, 270.00, 335.00, 'Active'),

        -- Rigix (Low stock example)
        (@MedRigix, 'RGX-204', DATEADD(MONTH, -7, @Today), DATEADD(DAY, 190, @Today), FORMAT(DATEADD(DAY, 190, @Today), 'MM/yyyy'), DATEADD(MONTH, -4, @Today), @Sup3, 95.00, 130.00, 'Active'),

        -- Azomax (Will be linked to a sample Recall)
        (@MedAzomax, 'AZM-609', DATEADD(MONTH, -6, @Today), DATEADD(DAY, 240, @Today), FORMAT(DATEADD(DAY, 240, @Today), 'MM/yyyy'), DATEADD(MONTH, -2, @Today), @Sup1, 410.00, 510.00, 'Active'),

        -- Disprin (Low stock + Critical)
        (@MedDisprin, 'DSP-109', DATEADD(MONTH, -21, @Today), DATEADD(DAY, 12, @Today), FORMAT(DATEADD(DAY, 12, @Today), 'MM/yyyy'), DATEADD(MONTH, -11, @Today), @Sup3, 180.00, 230.00, 'Active');

    -- Seed Inventory for each batch
    INSERT INTO dbo.Inventory (BatchID, QuantityReceived, AvailableQuantity, ReorderLevel)
    SELECT
        b.BatchID,
        CASE b.BatchNumber
            WHEN 'PAN-2401' THEN 50
            WHEN 'PAN-2502' THEN 60
            WHEN 'PAN-2508' THEN 120
            WHEN 'PAN-2603' THEN 200
            WHEN 'AUG-881'  THEN 40
            WHEN 'AUG-945'  THEN 90
            WHEN 'BRU-110'  THEN 30
            WHEN 'BRU-402'  THEN 150
            WHEN 'SRB-701'  THEN 80
            WHEN 'RSK-310'  THEN 50
            WHEN 'RSK-512'  THEN 100
            WHEN 'RGX-204'  THEN 40
            WHEN 'AZM-609'  THEN 45
            WHEN 'DSP-109'  THEN 35
            ELSE 50
        END AS QtyReceived,
        CASE b.BatchNumber
            WHEN 'PAN-2401' THEN 12
            WHEN 'PAN-2502' THEN 40
            WHEN 'PAN-2508' THEN 95
            WHEN 'PAN-2603' THEN 180
            WHEN 'AUG-881'  THEN 25
            WHEN 'AUG-945'  THEN 85
            WHEN 'BRU-110'  THEN 8
            WHEN 'BRU-402'  THEN 120
            WHEN 'SRB-701'  THEN 70
            WHEN 'RSK-310'  THEN 30
            WHEN 'RSK-512'  THEN 90
            WHEN 'RGX-204'  THEN 10   -- Low stock (<= 25)
            WHEN 'AZM-609'  THEN 45   -- Recalled
            WHEN 'DSP-109'  THEN 12   -- Low stock + Critical
            ELSE 25
        END AS AvailQty,
        CASE b.BatchNumber
            WHEN 'RGX-204' THEN 25
            WHEN 'DSP-109' THEN 20
            ELSE 20
        END AS ReorderLevel
    FROM dbo.Batches b;

    -- Initial StockTransactions
    INSERT INTO dbo.StockTransactions (BatchID, UserID, TransactionType, Quantity, TransactionDate, Reference, Remarks)
    SELECT
        b.BatchID,
        @AdminID,
        'Stock Received',
        i.QuantityReceived,
        DATEADD(DAY, -10, SYSDATETIME()),
        CONCAT('PO-', b.BatchNumber),
        'Initial sample inventory seed'
    FROM dbo.Batches b
    INNER JOIN dbo.Inventory i ON i.BatchID = b.BatchID;

    -- Sample Recall on AZM-609 (trigger trg_RecallBatches_MarkRecalled marks BatchStatus = 'Recalled')
    DECLARE @RecallBatchID INT = (SELECT BatchID FROM dbo.Batches WHERE BatchNumber = 'AZM-609');
    INSERT INTO dbo.MedicineRecalls (RecallTitle, Description, RecallDate, RecallStatus, CreatedBy)
    VALUES ('Azomax Batch AZM-609 Packaging Seal Recall',
            'Voluntary manufacturer recall due to blister seal defect on batch AZM-609.',
            DATEADD(DAY, -3, @Today), 'Active', @AdminID);

    DECLARE @RecallID INT = SCOPE_IDENTITY();
    INSERT INTO dbo.RecallBatches (RecallID, BatchID) VALUES (@RecallID, @RecallBatchID);

    INSERT INTO dbo.AuditLogs (UserID, Action, EntityType, EntityID, Details)
    VALUES (@AdminID, 'Seed Sample Data', 'Database', NULL, 'Populated initial pharmacy sample dataset.');
END
GO
