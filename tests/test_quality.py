import os
import pytest
from etl.quality_checks import QUALITY_RULES, run_quality_checks


def test_quality_rules_cover_star_schema():
    """Verify quality checks cover all four Star Schema tables."""
    all_sql = " ".join(query for _, query, _ in QUALITY_RULES)
    for table in ("Dim_Customer", "Dim_Product", "Dim_Date", "Fact_Sales"):
        assert table in all_sql, f"Missing quality checks for {table}"


def test_quality_rules_count():
    """Ensure comprehensive coverage of completeness, uniqueness, RI, and business rules."""
    assert len(QUALITY_RULES) >= 15


@pytest.mark.skipif(
    not os.getenv("WAREHOUSE_URL"),
    reason="WAREHOUSE_URL not configured in CI environment",
)
def test_live_warehouse_quality():
    """Run live SQL Server quality checks when WAREHOUSE_URL is provided."""
    assert run_quality_checks() is True
