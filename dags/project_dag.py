import logging
from datetime import timedelta
from pathlib import Path

import pendulum
from airflow import DAG
from airflow.operators.python import PythonOperator

logger = logging.getLogger("airflow.task")

WAREHOUSE_DIR = Path("/opt/airflow/data/warehouse")
OUTPUT_ROOT = Path("/opt/airflow/project/pipeline")


def log_failure(context):
    ti = context["task_instance"]
    logger.error("FAILED task=%s run=%s error=%s",
                 ti.task_id, context["run_id"], context.get("exception"))


def run_extract():
    from etl.extract import run_extraction

    logger.info("Extract started")
    counts = run_extraction()
    logger.info("Extract finished: %s", counts)


def run_transform():
    from etl.transform import clean_data

    logger.info("Transform started")
    clean_data()
    logger.info("Transform finished")


def run_load():
    from etl.load import load_to_db

    logger.info("Load started")
    load_to_db()
    logger.info("Load finished")


def save_success():
    # the output folder must exist, otherwise the task fails with a clear message
    if not OUTPUT_ROOT.exists():
        raise FileNotFoundError(f"Output folder not found: {OUTPUT_ROOT}")
    fact_path = WAREHOUSE_DIR / "fact_sales.csv"
    if not fact_path.exists():
        raise FileNotFoundError(f"Missing transform output: {fact_path}")

    rows = sum(1 for _ in open(fact_path, encoding="utf-8")) - 1
    stamp = pendulum.now("UTC").format("YYYYMMDD_HHmmss_SSS")
    run_dir = OUTPUT_ROOT / f"run_{stamp}"
    run_dir.mkdir(parents=True, exist_ok=False)
    (run_dir / "_SUCCESS.txt").write_text(
        f"Run succeeded at {pendulum.now('UTC').to_iso8601_string()}\n"
        f"fact_sales rows={rows}\n")
    logger.info("Success. Output in %s", run_dir)


with DAG(
    dag_id="ecommerce_project_pipeline",
    start_date=pendulum.datetime(2026, 10, 1, tz="UTC"),
    schedule="* * * * *",
    catchup=False,
    max_active_runs=1,
    default_args={
        "owner": "data_engineering",
        "retries": 3,
        "retry_delay": timedelta(seconds=120),
        "on_failure_callback": log_failure,
    },
) as dag:
    extract_data = PythonOperator(task_id="extract_data", python_callable=run_extract)
    transform_data = PythonOperator(task_id="transform_data", python_callable=run_transform)
    load_data = PythonOperator(task_id="load_data", python_callable=run_load)
    save_run = PythonOperator(task_id="save_run", python_callable=save_success)

    extract_data >> transform_data >> load_data >> save_run
