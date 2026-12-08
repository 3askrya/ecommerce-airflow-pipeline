import shutil
from pathlib import Path

import pandas as pd

from etl import transform

SOURCE = Path(__file__).resolve().parent.parent / "data" / "source_files"


def test_clean_data_builds_star_schema(tmp_path, monkeypatch):
    raw = tmp_path / "raw"
    raw.mkdir()
    for name in ("customers.csv", "orders.csv"):
        shutil.copy(SOURCE / name, raw / name)
    monkeypatch.setattr(transform, "RAW_DIR", raw)
    monkeypatch.setattr(transform, "WAREHOUSE_DIR", tmp_path / "warehouse")
    monkeypatch.setattr(transform, "REJECTED_DIR", tmp_path / "rejected")

    transform.clean_data()

    fact = pd.read_csv(tmp_path / "warehouse" / "fact_sales.csv")
    dim = pd.read_csv(tmp_path / "warehouse" / "dim_customer.csv")
    assert len(fact) > 0
    assert not dim["customer_id"].duplicated().any()
    assert (fact["quantity"] > 0).all()
    assert (tmp_path / "rejected" / "fact_sales_rejected.csv").exists()
