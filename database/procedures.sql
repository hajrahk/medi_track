/* ============================================================================
   MediTrackDB - Stored Procedures (Transactional Inventory, FEFO, Recall, Reports)
   ============================================================================ */

-- 1. Receive stock into a batch atomically
CREATE OR ALTER PROCEDURE dbo.sp_ReceiveStock
    @BatchID   INT,
    @UserID    INT,
    @Quantity  INT,
    @Reference NVARCHAR(100) = NULL,
    @Remarks   NVARCHAR(300) = NULL
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;

    IF @Quantity IS NULL OR @Quantity <= 0
        THROW 50001, 'Quantity to receive must be greater than zero.', 1;

    BEGIN TRY
        BEGIN TRANSACTION;

        IF NOT EXISTS (SELECT 1 FROM dbo.Batches WHERE BatchID = @BatchID)
            THROW 50002, 'Batch not found.', 1;

        IF EXISTS (SELECT 1 FROM dbo.Inventory WHERE BatchID = @BatchID)
        BEGIN
            UPDATE dbo.Inventory
            SET QuantityReceived  = QuantityReceived + @Quantity,
                AvailableQuantity = AvailableQuantity + @Quantity,
                LastUpdated       = SYSDATETIME()
            WHERE BatchID = @BatchID;
        END
        ELSE
        BEGIN
            INSERT INTO dbo.Inventory (BatchID, QuantityReceived, AvailableQuantity, ReorderLevel)
            VALUES (@BatchID, @Quantity, @Quantity, 20);
        END

        -- Re-activate depleted batch if not expired/recalled/quarantined
        UPDATE dbo.Batches
        SET BatchStatus = 'Active'
        WHERE BatchID = @BatchID
          AND BatchStatus = 'Depleted'
          AND ExpiryDate >= CAST(GETDATE() AS DATE);

        INSERT INTO dbo.StockTransactions (BatchID, UserID, TransactionType, Quantity, Reference, Remarks)
        VALUES (@BatchID, @UserID, 'Stock Received', @Quantity, @Reference, @Remarks);

        INSERT INTO dbo.AuditLogs (UserID, Action, EntityType, EntityID, Details)
        VALUES (@UserID, 'Stock Received', 'Batch', @BatchID,
                CONCAT('Received ', @Quantity, ' units. Ref: ', ISNULL(@Reference, 'N/A')));

        COMMIT TRANSACTION;
    END TRY
    BEGIN CATCH
        IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION;
        THROW;
    END CATCH
END;
GO

-- 2. Adjust, return, or quarantine stock safely (prevents negative stock)
CREATE OR ALTER PROCEDURE dbo.sp_AdjustStock
    @BatchID         INT,
    @UserID          INT,
    @TransactionType NVARCHAR(30),
    @QuantityDelta   INT,
    @Reference       NVARCHAR(100) = NULL,
    @Remarks         NVARCHAR(300) = NULL
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;

    IF @TransactionType NOT IN ('Stock Adjustment', 'Stock Returned', 'Stock Quarantined')
        THROW 50010, 'Invalid transaction type for adjustment.', 1;

    IF @QuantityDelta = 0
        THROW 50011, 'Quantity change must be non-zero.', 1;

    BEGIN TRY
        BEGIN TRANSACTION;

        DECLARE @CurrentQty INT;
        SELECT @CurrentQty = AvailableQuantity
        FROM dbo.Inventory WITH (UPDLOCK, HOLDLOCK)
        WHERE BatchID = @BatchID;

        IF @CurrentQty IS NULL
            THROW 50012, 'Inventory record not found for this batch.', 1;

        IF (@CurrentQty + @QuantityDelta) < 0
            THROW 50013, 'Insufficient available quantity; stock cannot become negative.', 1;

        UPDATE dbo.Inventory
        SET AvailableQuantity = AvailableQuantity + @QuantityDelta,
            LastUpdated       = SYSDATETIME()
        WHERE BatchID = @BatchID;

        IF @TransactionType = 'Stock Quarantined'
        BEGIN
            UPDATE dbo.Batches
            SET BatchStatus = 'Quarantined'
            WHERE BatchID = @BatchID;
        END

        INSERT INTO dbo.StockTransactions (BatchID, UserID, TransactionType, Quantity, Reference, Remarks)
        VALUES (@BatchID, @UserID, @TransactionType, @QuantityDelta, @Reference, @Remarks);

        INSERT INTO dbo.AuditLogs (UserID, Action, EntityType, EntityID, Details)
        VALUES (@UserID, @TransactionType, 'Batch', @BatchID,
                CONCAT('Delta: ', @QuantityDelta, '. ', ISNULL(@Remarks, '')));

        COMMIT TRANSACTION;
    END TRY
    BEGIN CATCH
        IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION;
        THROW;
    END CATCH
END;
GO

-- 3. Issue stock strictly by FEFO across one or multiple eligible batches
CREATE OR ALTER PROCEDURE dbo.sp_IssueStockFEFO
    @MedicineID INT,
    @UserID     INT,
    @Quantity   INT,
    @Reference  NVARCHAR(100) = NULL,
    @Remarks    NVARCHAR(300) = NULL
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;

    IF @Quantity IS NULL OR @Quantity <= 0
        THROW 50020, 'Issue quantity must be greater than zero.', 1;

    BEGIN TRY
        BEGIN TRANSACTION;

        DECLARE @TotalEligible INT;
        SELECT @TotalEligible = ISNULL(SUM(i.AvailableQuantity), 0)
        FROM dbo.Batches b
        INNER JOIN dbo.Inventory i WITH (UPDLOCK, HOLDLOCK) ON i.BatchID = b.BatchID
        WHERE b.MedicineID = @MedicineID
          AND b.BatchStatus = 'Active'
          AND b.ExpiryDate >= CAST(GETDATE() AS DATE)
          AND i.AvailableQuantity > 0
          AND NOT EXISTS (
              SELECT 1
              FROM dbo.RecallBatches rb
              INNER JOIN dbo.MedicineRecalls mr ON mr.RecallID = rb.RecallID
              WHERE rb.BatchID = b.BatchID AND mr.RecallStatus = 'Active'
          );

        IF @TotalEligible < @Quantity
            THROW 50021, 'Insufficient eligible (non-expired, non-recalled) stock for FEFO issuance.', 1;

        DECLARE @Allocations TABLE (
            BatchID      INT,
            BatchNumber  NVARCHAR(60),
            ExpiryDate   DATE,
            IssuedQty    INT
        );

        DECLARE @Remaining INT = @Quantity;
        DECLARE @BatchID INT, @BatchNumber NVARCHAR(60), @ExpiryDate DATE, @Avail INT, @Take INT;

        DECLARE fefo_cursor CURSOR LOCAL FAST_FORWARD FOR
            SELECT b.BatchID, b.BatchNumber, b.ExpiryDate, i.AvailableQuantity
            FROM dbo.Batches b
            INNER JOIN dbo.Inventory i ON i.BatchID = b.BatchID
            WHERE b.MedicineID = @MedicineID
              AND b.BatchStatus = 'Active'
              AND b.ExpiryDate >= CAST(GETDATE() AS DATE)
              AND i.AvailableQuantity > 0
              AND NOT EXISTS (
                  SELECT 1
                  FROM dbo.RecallBatches rb
                  INNER JOIN dbo.MedicineRecalls mr ON mr.RecallID = rb.RecallID
                  WHERE rb.BatchID = b.BatchID AND mr.RecallStatus = 'Active'
              )
            ORDER BY b.ExpiryDate ASC, b.BatchID ASC;

        OPEN fefo_cursor;
        FETCH NEXT FROM fefo_cursor INTO @BatchID, @BatchNumber, @ExpiryDate, @Avail;

        WHILE @@FETCH_STATUS = 0 AND @Remaining > 0
        BEGIN
            SET @Take = CASE WHEN @Avail >= @Remaining THEN @Remaining ELSE @Avail END;

            UPDATE dbo.Inventory
            SET AvailableQuantity = AvailableQuantity - @Take,
                LastUpdated       = SYSDATETIME()
            WHERE BatchID = @BatchID;

            IF @Avail = @Take
                UPDATE dbo.Batches SET BatchStatus = 'Depleted' WHERE BatchID = @BatchID;

            INSERT INTO dbo.StockTransactions (BatchID, UserID, TransactionType, Quantity, Reference, Remarks)
            VALUES (@BatchID, @UserID, 'Stock Issued', -@Take, @Reference,
                    ISNULL(@Remarks, 'FEFO stock issuance'));

            INSERT INTO dbo.AuditLogs (UserID, Action, EntityType, EntityID, Details)
            VALUES (@UserID, 'FEFO Stock Issued', 'Batch', @BatchID,
                    CONCAT('Issued ', @Take, ' units from batch ', @BatchNumber, ' (EXP ', CONVERT(VARCHAR(10), @ExpiryDate, 23), ')'));

            INSERT INTO @Allocations (BatchID, BatchNumber, ExpiryDate, IssuedQty)
            VALUES (@BatchID, @BatchNumber, @ExpiryDate, @Take);

            SET @Remaining = @Remaining - @Take;
            FETCH NEXT FROM fefo_cursor INTO @BatchID, @BatchNumber, @ExpiryDate, @Avail;
        END

        CLOSE fefo_cursor;
        DEALLOCATE fefo_cursor;

        COMMIT TRANSACTION;

        SELECT BatchID, BatchNumber, ExpiryDate, IssuedQty FROM @Allocations;
    END TRY
    BEGIN CATCH
        IF CURSOR_STATUS('local', 'fefo_cursor') >= 0
        BEGIN
            CLOSE fefo_cursor;
            DEALLOCATE fefo_cursor;
        END
        IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION;
        THROW;
    END CATCH
END;
GO

-- 4. Parameterized Expiry Report
CREATE OR ALTER PROCEDURE dbo.sp_GetExpiryReport
    @StatusFilter NVARCHAR(20) = NULL,
    @CategoryID   INT          = NULL
AS
BEGIN
    SET NOCOUNT ON;

    SELECT
        BatchID,
        MedicineID,
        MedicineName,
        Strength,
        DosageForm,
        CategoryName,
        ManufacturerName,
        BatchNumber,
        ExpiryDate,
        OriginalExpiryText,
        BatchStatus,
        AvailableQuantity,
        DaysRemaining,
        ExpiryStatus,
        IsRecalled
    FROM dbo.vw_BatchInventoryDetails
    WHERE (@StatusFilter IS NULL OR ExpiryStatus = @StatusFilter)
      AND (@CategoryID IS NULL OR CategoryID = @CategoryID)
    ORDER BY ExpiryDate ASC, MedicineName ASC;
END;
GO
