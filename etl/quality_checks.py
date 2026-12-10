from __future__ import annotations
import logging
import os
import sys
from pathlib import Path
from sqlalchemy import create_engine, text

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger("data_quality")


def load_env_file(env_path: str = ".env") -> None:
    """Load key=value pairs from .env if present without external dependencies."""
    path = Path(env_path)
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


def resolve_data_dir(subpath: str) -> Path:
    """Support both Airflow Docker container paths and local repository paths."""
    docker_path = Path("/opt/airflow/data") / subpath
    return docker_path if docker_path.exists() else Path("data") / subpath


QUALITY_RULES = [
    # 1. Completeness: Tables must not be empty
    ("Dim_Customer row count > 0", "SELECT COUNT(*) FROM [dbo].[Dim_Customer]", lambda v: v > 0),
    ("Dim_Product row count > 0", "SELECT COUNT(*) FROM [dbo].[Dim_Product]", lambda v: v > 0),
    ("Dim_Date row count > 0", "SELECT COUNT(*) FROM [dbo].[Dim_Date]", lambda v: v > 0),
    ("Fact_Sales row count > 0", "SELECT COUNT(*) FROM [dbo].[Fact_Sales]", lambda v: v > 0),

    # 2. Null Checks on Business Keys & Measures
    (
        "Dim_Customer has zero NULL CustomerID",
        "SELECT COUNT(*) FROM [dbo].[Dim_Customer] WHERE [CustomerID] IS NULL OR LTRIM(RTRIM([CustomerID])) = ''",
        lambda v: v == 0,
    ),
    (
        "Dim_Product has zero NULL ProductID",
        "SELECT COUNT(*) FROM [dbo].[Dim_Product] WHERE [ProductID] IS NULL",
        lambda v: v == 0,
    ),
    (
        "Fact_Sales has zero NULL OrderID or Foreign Keys",
        """
        SELECT COUNT(*) FROM [dbo].[Fact_Sales]
        WHERE [OrderID] IS NULL
           OR [CustomerKey] IS NULL
           OR [ProductKey] IS NULL
           OR [DateKey] IS NULL
        """,
        lambda v: v == 0,
    ),

    # 3. Uniqueness Checks on Dimension Business Keys
    (
        "Dim_Customer CustomerID uniqueness",
        "SELECT COUNT(*) - COUNT(DISTINCT [CustomerID]) FROM [dbo].[Dim_Customer]",
        lambda v: v == 0,
    ),
    (
        "Dim_Product ProductID uniqueness",
        "SELECT COUNT(*) - COUNT(DISTINCT [ProductID]) FROM [dbo].[Dim_Product]",
        lambda v: v == 0,
    ),
    (
        "Dim_Date FullDate uniqueness",
        "SELECT COUNT(*) - COUNT(DISTINCT [FullDate]) FROM [dbo].[Dim_Date]",
        lambda v: v == 0,
    ),

    # 4. Referential Integrity (Orphan Foreign Keys)
    (
        "Fact_Sales valid CustomerKey references",
        """
        SELECT COUNT(*) FROM [dbo].[Fact_Sales] f
        LEFT JOIN [dbo].[Dim_Customer] c ON f.[CustomerKey] = c.[CustomerKey]
        WHERE c.[CustomerKey] IS NULL
        """,
        lambda v: v == 0,
    ),
    (
        "Fact_Sales valid ProductKey references",
        """
        SELECT COUNT(*) FROM [dbo].[Fact_Sales] f
        LEFT JOIN [dbo].[Dim_Product] p ON f.[ProductKey] = p.[ProductKey]
        WHERE p.[ProductKey] IS NULL
        """,
        lambda v: v == 0,
    ),
    (
        "Fact_Sales valid DateKey references",
        """
        SELECT COUNT(*) FROM [dbo].[Fact_Sales] f
        LEFT JOIN [dbo].[Dim_Date] d ON f.[DateKey] = d.[DateKey]
        WHERE d.[DateKey] IS NULL
        """,
        lambda v: v == 0,
    ),

    # 5. Business Logic & Domain Constraints
    (
        "Fact_Sales positive Quantity (> 0)",
        "SELECT COUNT(*) FROM [dbo].[Fact_Sales] WHERE [Quantity] <= 0",
        lambda v: v == 0,
    ),
    (
        "Fact_Sales non-negative UnitPrice & TotalAmount",
        "SELECT COUNT(*) FROM [dbo].[Fact_Sales] WHERE [UnitPrice] < 0 OR [TotalAmount] < 0",
        lambda v: v == 0,
    ),
    (
        "Fact_Sales DiscountPct within [0, 100]",
        "SELECT COUNT(*) FROM [dbo].[Fact_Sales] WHERE [DiscountPct] IS NOT NULL AND ([DiscountPct] < 0 OR [DiscountPct] > 100)",
        lambda v: v == 0,
    ),
]


def reconcile_fact_sales_count(conn) -> bool:
    """Verify SQL Server Fact_Sales row count covers the transformed warehouse CSV."""
    fact_csv = resolve_data_dir("warehouse") / "fact_sales.csv"
    if not fact_csv.exists():
        logger.info("Skipping CSV reconciliation (%s not found locally).", fact_csv)
        return True

    with fact_csv.open("r", encoding="utf-8") as f:
        csv_rows = max(sum(1 for line in f if line.strip()) - 1, 0)

    db_rows = conn.execute(text("SELECT COUNT(*) FROM [dbo].[Fact_Sales]")).scalar()
    passed = db_rows >= csv_rows
    status = "PASS" if passed else "FAIL"
    logger.info(
        "[%s] Fact_Sales reconciliation (warehouse_db=%d, transformed_csv=%d)",
        status,
        db_rows,
        csv_rows,
    )
    return passed


def check_rejected_records() -> dict:
    """Summarize quarantined records isolated during transformation."""
    rejected_dir = resolve_data_dir("rejected")
    summary = {}
    if not rejected_dir.exists():
        return summary
    for csv_file in rejected_dir.glob("*.csv"):
        with csv_file.open("r", encoding="utf-8", errors="ignore") as f:
            row_count = max(sum(1 for _ in f) - 1, 0)
        summary[csv_file.name] = row_count
        logger.info("Quarantined file %s: %d rejected rows", csv_file.name, row_count)
    return summary


def run_quality_checks(warehouse_url: str | None = None) -> bool:
    """Execute all warehouse data quality assertions against SQL Server."""
    load_env_file()
    db_url = warehouse_url or os.getenv("WAREHOUSE_URL")
    if not db_url:
        raise ValueError("WAREHOUSE_URL is not set. Define it in .env or environment variables.")

    logger.info("Connecting to SQL Server Data Warehouse for quality verification...")
    engine = create_engine(db_url)
    failures = []

    with engine.connect() as conn:
        for rule_name, query, predicate in QUALITY_RULES:
            result = conn.execute(text(query)).scalar()
            if predicate(result):
                logger.info("[PASS] %s (value=%s)", rule_name, result)
            else:
                logger.error("[FAIL] %s (value=%s)", rule_name, result)
                failures.append((rule_name, result))

        if not reconcile_fact_sales_count(conn):
            failures.append(("Fact_Sales CSV-to-DB row reconciliation", "db < csv"))

    check_rejected_records()

    if failures:
        failed_names = ", ".join(name for name, _ in failures)
        raise RuntimeError(f"Data quality checks failed ({len(failures)}): {failed_names}")

    logger.info("All %d warehouse data quality checks passed successfully!", len(QUALITY_RULES))
    return True


if __name__ == "__main__":
    try:
        run_quality_checks()
    except Exception as exc:
        logger.error("Quality verification aborted: %s", exc)
        sys.exit(1)
