/* ============================================================================
   MediTrackDB - Complete Relational Database Schema (14 Core Tables + Settings)
   Target: Microsoft SQL Server
   Idempotent: Safe to re-run via python scripts/init_db.py
   ============================================================================ */

-- 1. Roles
IF OBJECT_ID('dbo.Roles', 'U') IS NULL
CREATE TABLE dbo.Roles (
    RoleID      INT IDENTITY(1,1) CONSTRAINT PK_Roles PRIMARY KEY,
    RoleName    NVARCHAR(50)  NOT NULL CONSTRAINT UQ_Roles_RoleName UNIQUE,
    Description NVARCHAR(255) NULL
);
GO

-- 2. Users
IF OBJECT_ID('dbo.Users', 'U') IS NULL
CREATE TABLE dbo.Users (
    UserID       INT IDENTITY(1,1) CONSTRAINT PK_Users PRIMARY KEY,
    FullName     NVARCHAR(100) NOT NULL,
    Username     NVARCHAR(50)  NOT NULL CONSTRAINT UQ_Users_Username UNIQUE,
    Email        NVARCHAR(150) NOT NULL CONSTRAINT UQ_Users_Email UNIQUE,
    PasswordHash NVARCHAR(255) NOT NULL,
    RoleID       INT NOT NULL CONSTRAINT FK_Users_Roles REFERENCES dbo.Roles(RoleID),
    IsActive     BIT NOT NULL CONSTRAINT DF_Users_IsActive DEFAULT 1,
    CreatedAt    DATETIME2 NOT NULL CONSTRAINT DF_Users_CreatedAt DEFAULT SYSDATETIME()
);
GO

-- 3. Categories
IF OBJECT_ID('dbo.Categories', 'U') IS NULL
CREATE TABLE dbo.Categories (
    CategoryID   INT IDENTITY(1,1) CONSTRAINT PK_Categories PRIMARY KEY,
    CategoryName NVARCHAR(100) NOT NULL CONSTRAINT UQ_Categories_Name UNIQUE,
    Description  NVARCHAR(255) NULL
);
GO

-- 4. Manufacturers
IF OBJECT_ID('dbo.Manufacturers', 'U') IS NULL
CREATE TABLE dbo.Manufacturers (
    ManufacturerID     INT IDENTITY(1,1) CONSTRAINT PK_Manufacturers PRIMARY KEY,
    ManufacturerName   NVARCHAR(150) NOT NULL CONSTRAINT UQ_Manufacturers_Name UNIQUE,
    ContactInformation NVARCHAR(150) NULL,
    Address            NVARCHAR(255) NULL
);
GO

-- 5. Suppliers
IF OBJECT_ID('dbo.Suppliers', 'U') IS NULL
CREATE TABLE dbo.Suppliers (
    SupplierID    INT IDENTITY(1,1) CONSTRAINT PK_Suppliers PRIMARY KEY,
    SupplierName  NVARCHAR(150) NOT NULL CONSTRAINT UQ_Suppliers_Name UNIQUE,
    ContactNumber NVARCHAR(50)  NULL,
    Email         NVARCHAR(150) NULL,
    Address       NVARCHAR(255) NULL
);
GO

-- 6. Medicines (General catalogue, separated from batch-specific data)
IF OBJECT_ID('dbo.Medicines', 'U') IS NULL
CREATE TABLE dbo.Medicines (
    MedicineID     INT IDENTITY(1,1) CONSTRAINT PK_Medicines PRIMARY KEY,
    MedicineName   NVARCHAR(150) NOT NULL,
    GenericName    NVARCHAR(150) NULL,
    Strength       NVARCHAR(60)  NULL,
    DosageForm     NVARCHAR(60)  NULL,
    PackSize       NVARCHAR(60)  NULL,
    CategoryID     INT NOT NULL CONSTRAINT FK_Medicines_Categories REFERENCES dbo.Categories(CategoryID),
    ManufacturerID INT NOT NULL CONSTRAINT FK_Medicines_Manufacturers REFERENCES dbo.Manufacturers(ManufacturerID),
    Description    NVARCHAR(500) NULL,
    IsActive       BIT NOT NULL CONSTRAINT DF_Medicines_IsActive DEFAULT 1,
    CreatedAt      DATETIME2 NOT NULL CONSTRAINT DF_Medicines_CreatedAt DEFAULT SYSDATETIME(),
    CONSTRAINT UQ_Medicines_Identity UNIQUE (MedicineName, Strength, DosageForm)
);
GO

-- 7. Batches (Batch-specific manufacturing/expiry dates, supplier, pricing, status)
IF OBJECT_ID('dbo.Batches', 'U') IS NULL
CREATE TABLE dbo.Batches (
    BatchID            INT IDENTITY(1,1) CONSTRAINT PK_Batches PRIMARY KEY,
    MedicineID         INT NOT NULL CONSTRAINT FK_Batches_Medicines REFERENCES dbo.Medicines(MedicineID),
    BatchNumber        NVARCHAR(60)  NOT NULL,
    ManufacturingDate  DATE          NULL,
    ExpiryDate         DATE          NOT NULL,
    OriginalExpiryText NVARCHAR(60)  NULL,
    ReceivedDate       DATE          NOT NULL CONSTRAINT DF_Batches_ReceivedDate DEFAULT CAST(GETDATE() AS DATE),
    SupplierID         INT           NULL CONSTRAINT FK_Batches_Suppliers REFERENCES dbo.Suppliers(SupplierID),
    PurchasePrice      DECIMAL(10,2) NOT NULL CONSTRAINT DF_Batches_PurchasePrice DEFAULT 0,
    SellingPrice       DECIMAL(10,2) NOT NULL CONSTRAINT DF_Batches_SellingPrice DEFAULT 0,
    BatchStatus        NVARCHAR(20)  NOT NULL CONSTRAINT DF_Batches_Status DEFAULT 'Active',
    CreatedAt          DATETIME2     NOT NULL CONSTRAINT DF_Batches_CreatedAt DEFAULT SYSDATETIME(),
    CONSTRAINT UQ_Batches_Medicine_BatchNumber UNIQUE (MedicineID, BatchNumber),
    CONSTRAINT CK_Batches_DateOrder CHECK (ManufacturingDate IS NULL OR ManufacturingDate <= ExpiryDate),
    CONSTRAINT CK_Batches_Prices CHECK (PurchasePrice >= 0 AND SellingPrice >= 0),
    CONSTRAINT CK_Batches_Status CHECK (BatchStatus IN ('Active', 'Expired', 'Quarantined', 'Recalled', 'Depleted'))
);
GO

-- 8. Inventory (One-to-one with Batches)
IF OBJECT_ID('dbo.Inventory', 'U') IS NULL
CREATE TABLE dbo.Inventory (
    InventoryID       INT IDENTITY(1,1) CONSTRAINT PK_Inventory PRIMARY KEY,
    BatchID           INT NOT NULL CONSTRAINT UQ_Inventory_BatchID UNIQUE
                                   CONSTRAINT FK_Inventory_Batches REFERENCES dbo.Batches(BatchID),
    QuantityReceived  INT NOT NULL CONSTRAINT DF_Inventory_QtyReceived DEFAULT 0,
    AvailableQuantity INT NOT NULL CONSTRAINT DF_Inventory_QtyAvailable DEFAULT 0,
    ReorderLevel      INT NOT NULL CONSTRAINT DF_Inventory_ReorderLevel DEFAULT 20,
    LastUpdated       DATETIME2 NOT NULL CONSTRAINT DF_Inventory_LastUpdated DEFAULT SYSDATETIME(),
    CONSTRAINT CK_Inventory_NonNegative CHECK (
        QuantityReceived >= 0 AND AvailableQuantity >= 0 AND ReorderLevel >= 0
    )
);
GO

-- 9. MedicineImages (Original + Processed images; nullable MedicineID/BatchID before verification)
IF OBJECT_ID('dbo.MedicineImages', 'U') IS NULL
CREATE TABLE dbo.MedicineImages (
    ImageID            INT IDENTITY(1,1) CONSTRAINT PK_MedicineImages PRIMARY KEY,
    MedicineID         INT NULL CONSTRAINT FK_MedicineImages_Medicines REFERENCES dbo.Medicines(MedicineID),
    BatchID            INT NULL CONSTRAINT FK_MedicineImages_Batches REFERENCES dbo.Batches(BatchID),
    OriginalImagePath  NVARCHAR(300) NOT NULL,
    ProcessedImagePath NVARCHAR(300) NULL,
    UploadedBy         INT NOT NULL CONSTRAINT FK_MedicineImages_Users REFERENCES dbo.Users(UserID),
    UploadedAt         DATETIME2 NOT NULL CONSTRAINT DF_MedicineImages_UploadedAt DEFAULT SYSDATETIME()
);
GO

-- 10. OCRResults (Preserves raw OCR output separately from verified records)
IF OBJECT_ID('dbo.OCRResults', 'U') IS NULL
CREATE TABLE dbo.OCRResults (
    OCRID                      INT IDENTITY(1,1) CONSTRAINT PK_OCRResults PRIMARY KEY,
    ImageID                    INT NOT NULL CONSTRAINT FK_OCRResults_Images REFERENCES dbo.MedicineImages(ImageID),
    RawExtractedText           NVARCHAR(MAX) NULL,
    ExtractedMedicineName      NVARCHAR(150) NULL,
    ExtractedBatchNumber       NVARCHAR(60)  NULL,
    ExtractedManufacturingDate NVARCHAR(60)  NULL,
    ExtractedExpiryDate        NVARCHAR(60)  NULL,
    OCRConfidence              DECIMAL(5,2)  NULL,
    VerificationStatus         NVARCHAR(20)  NOT NULL CONSTRAINT DF_OCRResults_Status DEFAULT 'Pending',
    VerifiedBy                 INT NULL CONSTRAINT FK_OCRResults_VerifiedBy REFERENCES dbo.Users(UserID),
    VerifiedAt                 DATETIME2 NULL,
    CONSTRAINT CK_OCRResults_Status CHECK (VerificationStatus IN ('Pending', 'Verified', 'Rejected')),
    CONSTRAINT CK_OCRResults_Confidence CHECK (OCRConfidence IS NULL OR (OCRConfidence >= 0 AND OCRConfidence <= 100))
);
GO

-- 11. StockTransactions (Complete movement ledger)
IF OBJECT_ID('dbo.StockTransactions', 'U') IS NULL
CREATE TABLE dbo.StockTransactions (
    TransactionID   INT IDENTITY(1,1) CONSTRAINT PK_StockTransactions PRIMARY KEY,
    BatchID         INT NOT NULL CONSTRAINT FK_StockTransactions_Batches REFERENCES dbo.Batches(BatchID),
    UserID          INT NOT NULL CONSTRAINT FK_StockTransactions_Users REFERENCES dbo.Users(UserID),
    TransactionType NVARCHAR(30)  NOT NULL,
    Quantity        INT           NOT NULL,
    TransactionDate DATETIME2     NOT NULL CONSTRAINT DF_StockTransactions_Date DEFAULT SYSDATETIME(),
    Reference       NVARCHAR(100) NULL,
    Remarks         NVARCHAR(300) NULL,
    CONSTRAINT CK_StockTransactions_Type CHECK (
        TransactionType IN (
            'Stock Received', 'Stock Issued', 'Stock Adjustment',
            'Stock Returned', 'Stock Quarantined'
        )
    ),
    CONSTRAINT CK_StockTransactions_Qty CHECK (Quantity <> 0)
);
GO

-- 12. MedicineRecalls
IF OBJECT_ID('dbo.MedicineRecalls', 'U') IS NULL
CREATE TABLE dbo.MedicineRecalls (
    RecallID     INT IDENTITY(1,1) CONSTRAINT PK_MedicineRecalls PRIMARY KEY,
    RecallTitle  NVARCHAR(150) NOT NULL,
    Description  NVARCHAR(500) NULL,
    RecallDate   DATE          NOT NULL CONSTRAINT DF_MedicineRecalls_Date DEFAULT CAST(GETDATE() AS DATE),
    RecallStatus NVARCHAR(20)  NOT NULL CONSTRAINT DF_MedicineRecalls_Status DEFAULT 'Active',
    CreatedBy    INT NOT NULL CONSTRAINT FK_MedicineRecalls_Users REFERENCES dbo.Users(UserID),
    CONSTRAINT CK_MedicineRecalls_Status CHECK (RecallStatus IN ('Active', 'Resolved', 'Cancelled'))
);
GO

-- 13. RecallBatches (Many-to-many junction table with composite PK)
IF OBJECT_ID('dbo.RecallBatches', 'U') IS NULL
CREATE TABLE dbo.RecallBatches (
    RecallID INT NOT NULL CONSTRAINT FK_RecallBatches_Recalls REFERENCES dbo.MedicineRecalls(RecallID),
    BatchID  INT NOT NULL CONSTRAINT FK_RecallBatches_Batches REFERENCES dbo.Batches(BatchID),
    CONSTRAINT PK_RecallBatches PRIMARY KEY (RecallID, BatchID)
);
GO

-- 14. AuditLogs
IF OBJECT_ID('dbo.AuditLogs', 'U') IS NULL
CREATE TABLE dbo.AuditLogs (
    AuditID    INT IDENTITY(1,1) CONSTRAINT PK_AuditLogs PRIMARY KEY,
    UserID     INT NULL CONSTRAINT FK_AuditLogs_Users REFERENCES dbo.Users(UserID),
    Action     NVARCHAR(100) NOT NULL,
    EntityType NVARCHAR(60)  NOT NULL,
    EntityID   INT           NULL,
    ActionDate DATETIME2     NOT NULL CONSTRAINT DF_AuditLogs_Date DEFAULT SYSDATETIME(),
    Details    NVARCHAR(500) NULL
);
GO

-- 15. SystemSettings (Configurable thresholds e.g. EXPIRY_CRITICAL_DAYS, EXPIRY_NEAR_DAYS)
IF OBJECT_ID('dbo.SystemSettings', 'U') IS NULL
CREATE TABLE dbo.SystemSettings (
    SettingKey   NVARCHAR(60)  CONSTRAINT PK_SystemSettings PRIMARY KEY,
    SettingValue NVARCHAR(200) NOT NULL,
    Description  NVARCHAR(255) NULL,
    UpdatedAt    DATETIME2     NOT NULL CONSTRAINT DF_SystemSettings_UpdatedAt DEFAULT SYSDATETIME()
);
GO
