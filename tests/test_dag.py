from airflow.models import DagBag


def test_dag_loads_without_errors():
    bag = DagBag("dags", include_examples=False)
    assert bag.import_errors == {}
    assert "ecommerce_project_pipeline" in bag.dags


def test_dag_tasks_and_order():
    dag = DagBag("dags", include_examples=False).dags["ecommerce_project_pipeline"]
    assert [t.task_id for t in dag.topological_sort()] == [
        "extract_data", "transform_data", "load_data", "save_run"]
