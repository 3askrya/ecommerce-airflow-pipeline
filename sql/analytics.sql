
USE ecommerce_dw;
GO

-- 1. Indexes for Fact_Sales

IF NOT EXISTS (
    SELECT 1 FROM sys.indexes
    WHERE name = 'IX_FactSales_CustomerKey'
    AND object_id = OBJECT_ID('Fact_Sales')
)
CREATE INDEX IX_FactSales_CustomerKey
ON Fact_Sales(CustomerKey);
GO

IF NOT EXISTS (
    SELECT 1 FROM sys.indexes
    WHERE name = 'IX_FactSales_ProductKey'
    AND object_id = OBJECT_ID('Fact_Sales')
)
CREATE INDEX IX_FactSales_ProductKey
ON Fact_Sales(ProductKey);
GO

IF NOT EXISTS (
    SELECT 1 FROM sys.indexes
    WHERE name = 'IX_FactSales_DateKey'
    AND object_id = OBJECT_ID('Fact_Sales')
)
CREATE INDEX IX_FactSales_DateKey
ON Fact_Sales(DateKey);
GO


USE ecommerce_dw;
GO

CREATE OR ALTER VIEW vw_SalesDetails
AS
SELECT
    F.SalesKey,
    F.OrderID,
    C.CustomerName,
    C.Country,
    P.ProductName,
    P.Category,
    D.FullDate,
    F.Quantity,
    F.UnitPrice,
    F.TotalAmount
FROM Fact_Sales F
INNER JOIN Dim_Customer C
    ON F.CustomerKey = C.CustomerKey
INNER JOIN Dim_Product P
    ON F.ProductKey = P.ProductKey
INNER JOIN Dim_Date D
    ON F.DateKey = D.DateKey;
GO


CREATE OR ALTER VIEW vw_MonthlySales
AS
SELECT
    D.Year,
    D.Month,
    P.Category,
    COUNT(DISTINCT F.OrderID) AS TotalOrders,
    SUM(F.Quantity) AS TotalQuantity,
    SUM(F.TotalAmount) AS TotalSales
FROM Fact_Sales F
INNER JOIN Dim_Date D
    ON F.DateKey = D.DateKey
INNER JOIN Dim_Product P
    ON F.ProductKey = P.ProductKey
GROUP BY
    D.Year,
    D.Month,
    P.Category;
GO
