-- Azure SQL table definition for Little Joe's daily summaries
IF NOT EXISTS (
    SELECT *
    FROM sys.objects
    WHERE object_id = OBJECT_ID(N'dbo.daily_summary')
      AND type = N'U'
)
BEGIN
    CREATE TABLE dbo.daily_summary (
        date NVARCHAR(20) PRIMARY KEY,
        total_orders INT NOT NULL,
        total_revenue DECIMAL(10, 2) NOT NULL,
        most_popular_pizza NVARCHAR(100) NOT NULL,
        total_driver_commission DECIMAL(10, 2) NOT NULL
    );
END;
