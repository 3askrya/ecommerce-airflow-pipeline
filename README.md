# E-Commerce Data Pipeline: Airflow orchestration

An Airflow DAG (`ecommerce_project_pipeline`) that runs the pipeline end to end:

```text
extract_data  ->  transform_data  ->  load_data  ->  save_run
```

| Task | What it does | Code |
|---|---|---|
| `extract_data` | Pulls products from the FakeStore API (3 attempts, then a saved copy in `data/sample/products.json`), copies `customers.csv` and `orders.csv` from `data/source_files` to `data/raw`, validates them | `etl/extract.py` |
| `transform_data` | Cleans the raw files and builds `dim_customer`, `dim_date`, `fact_sales` (rejected rows go to `data/rejected`) | `etl/transform.py` |
| `load_data` | Loads the star schema into SQL Server (`Dim_Product`, `Dim_Customer`, `Dim_Date`, `Fact_Sales`). Idempotent: rows already loaded are skipped, so re-runs add nothing. Fails the task if any loader fails | `etl/load*.py` |
| `save_run` | Creates a `run_<timestamp>` folder in `output/pipeline` with a `_SUCCESS.txt` file. Fails with a clear message if the output folder is missing | `dags/project_dag.py` |

The DAG runs every minute, with `retries=3`, a 2-minute retry delay, and a failure callback that logs the task and the error.

## Run it

0. In SQL Server, run `sql/schema.sql` then `sql/analytics.sql` once (creates tables and views in `ecommerce_dw`).
1. Copy `.env.example` to `.env` and set `WAREHOUSE_URL` (never commit `.env`).
2. Put the products file in `data/sample/products.json` (used when the API is unreachable).
3. Start Airflow:

```bash
docker compose build
docker compose up airflow-init
docker compose up -d
```

4. Open http://localhost:8080 (user `airflow`, password `airflow`), enable `ecommerce_project_pipeline`, and trigger it.
5. Each successful run adds a folder under `output/pipeline`.
## Notes on `load_data`

`load_data` loads the star schema into SQL Server, so it needs a reachable database:

1. Create the database `ecommerce_dw` and run `sql/schema.sql`, then `sql/analytics.sql`.
2. Put your connection string in `.env` as `WAREHOUSE_URL` (see `.env.example`).

Without a database, `extract_data` and `transform_data` still run, and `load_data` fails with a clear error. All loaders are idempotent: re-running the DAG skips rows that are already loaded.
## Tests

```bash
pip install apache-airflow==2.8.4 pandas requests pytest
pytest
```

`tests/test_dag.py` checks the DAG loads with no import errors and the task order. `tests/test_transform.py` runs the transform on the sample data. GitHub Actions runs both on every push (`.github/workflows/ci.yml`).

## Folders

```text
dags/    the DAG
etl/     extract.py, transform.py (called by the DAG)
data/    source_files (input), sample (saved products), raw / warehouse / rejected (created at run time)
output/  one folder per successful run
tests/   pytest tests
```
