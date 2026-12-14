/* ============================================================================
   MediTrackDB - Performance Indexes
   Covers search, FEFO sorting, expiry monitoring, and FK join paths.
   ============================================================================ */

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_Medicines_Name' AND object_id = OBJECT_ID('dbo.Medicines'))
    CREATE NONCLUSTERED INDEX IX_Medicines_Name ON dbo.Medicines (MedicineName, GenericName);
GO

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_Medicines_Category_Manufacturer' AND object_id = OBJECT_ID('dbo.Medicines'))
    CREATE NONCLUSTERED INDEX IX_Medicines_Category_Manufacturer ON dbo.Medicines (CategoryID, ManufacturerID);
GO

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_Batches_FEFO' AND object_id = OBJECT_ID('dbo.Batches'))
    CREATE NONCLUSTERED INDEX IX_Batches_FEFO ON dbo.Batches (MedicineID, BatchStatus, ExpiryDate) INCLUDE (BatchNumber);
GO

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_Batches_ExpiryDate' AND object_id = OBJECT_ID('dbo.Batches'))
    CREATE NONCLUSTERED INDEX IX_Batches_ExpiryDate ON dbo.Batches (ExpiryDate, BatchStatus);
GO

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_Inventory_AvailableQty' AND object_id = OBJECT_ID('dbo.Inventory'))
    CREATE NONCLUSTERED INDEX IX_Inventory_AvailableQty ON dbo.Inventory (AvailableQuantity, ReorderLevel) INCLUDE (BatchID);
GO

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_StockTransactions_Batch_Date' AND object_id = OBJECT_ID('dbo.StockTransactions'))
    CREATE NONCLUSTERED INDEX IX_StockTransactions_Batch_Date ON dbo.StockTransactions (BatchID, TransactionDate DESC);
GO

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_StockTransactions_Date' AND object_id = OBJECT_ID('dbo.StockTransactions'))
    CREATE NONCLUSTERED INDEX IX_StockTransactions_Date ON dbo.StockTransactions (TransactionDate DESC, TransactionType);
GO

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_OCRResults_Image_Status' AND object_id = OBJECT_ID('dbo.OCRResults'))
    CREATE NONCLUSTERED INDEX IX_OCRResults_Image_Status ON dbo.OCRResults (ImageID, VerificationStatus);
GO

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_AuditLogs_Date' AND object_id = OBJECT_ID('dbo.AuditLogs'))
    CREATE NONCLUSTERED INDEX IX_AuditLogs_Date ON dbo.AuditLogs (ActionDate DESC, EntityType);
GO
