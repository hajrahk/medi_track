/* ============================================================================
   MediTrackDB - Triggers
   Used for timestamp maintenance and recall safety (not sole inventory control).
   ============================================================================ */

-- 1. Keep Inventory.LastUpdated current whenever a row is modified
CREATE OR ALTER TRIGGER dbo.trg_Inventory_UpdateTimestamp
ON dbo.Inventory
AFTER UPDATE
AS
BEGIN
    SET NOCOUNT ON;
    IF NOT UPDATE(LastUpdated)
    BEGIN
        UPDATE i
        SET LastUpdated = SYSDATETIME()
        FROM dbo.Inventory i
        INNER JOIN inserted ins ON ins.InventoryID = i.InventoryID;
    END
END;
GO

-- 2. Automatically mark a batch as 'Recalled' when linked to an active recall
CREATE OR ALTER TRIGGER dbo.trg_RecallBatches_MarkRecalled
ON dbo.RecallBatches
AFTER INSERT
AS
BEGIN
    SET NOCOUNT ON;
    UPDATE b
    SET b.BatchStatus = 'Recalled'
    FROM dbo.Batches b
    INNER JOIN inserted ins ON ins.BatchID = b.BatchID
    INNER JOIN dbo.MedicineRecalls mr ON mr.RecallID = ins.RecallID
    WHERE mr.RecallStatus = 'Active';
END;
GO
