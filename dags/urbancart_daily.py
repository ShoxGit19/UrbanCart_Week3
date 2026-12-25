"""
UrbanCart daily sales pipeline (Week 3).

Every day at 06:00 Tashkent time, load yesterday's POS files into the warehouse, check the data
quality, publish the mart and write the daily report. Requirements: TASKS.md, T8-T10.

Tasks:   [wait_for_sales, create_tables] >> load_sales >> check_quality >> build_daily_summary >> write_report

Useful imports (Airflow 3):
    import pendulum
    from airflow.sdk import DAG, task, Variable
    from airflow.sdk.exceptions import AirflowFailException
    from airflow.providers.standard.sensors.python import PythonSensor
    from airflow.providers.postgres.hooks.postgres import PostgresHook

Your pipeline code is the `urbancart` package in include/ (it's on PYTHONPATH):
    from urbancart import files, transform, warehouse, report
"""
from __future__ import annotations

from contextlib import closing
from datetime import timedelta
from pathlib import Path

import pendulum
from airflow.providers.standard.sensors.python import PythonSensor
from airflow.sdk import DAG, Variable, chain, get_current_context, task
from airflow.sdk.exceptions import AirflowFailException


def _business_date():
    logical_date = get_current_context().get("logical_date")
    if logical_date is None:
        raise AirflowFailException("Set a logical date to select the previous business day.")
    return logical_date.in_timezone("Asia/Tashkent").date() - timedelta(days=1)


def _landing_dir():
    return Variable.get("urbancart_landing_dir", default="/opt/airflow/data/landing")


def _connection():
    from airflow.providers.postgres.hooks.postgres import PostgresHook

    return PostgresHook(postgres_conn_id="urbancart_dw").get_conn()


def _sales_ready():
    from urbancart import files

    min_share = float(Variable.get("urbancart_min_store_share", default="0.8"))
    return files.sales_ready(_landing_dir(), _business_date(), min_share)


with DAG(
    dag_id="urbancart_daily",
    schedule="0 6 * * *",
    start_date=pendulum.datetime(2026, 12, 2, tz="Asia/Tashkent"),
    end_date=pendulum.datetime(2026, 12, 15, 6, tz="Asia/Tashkent"),
    catchup=True,
    max_active_runs=1,
    default_args={"owner": "data-team", "retries": 2, "retry_delay": timedelta(minutes=5)},
    tags=["urbancart"],
) as dag:
    wait_for_sales = PythonSensor(
        task_id="wait_for_sales",
        python_callable=_sales_ready,
        mode="reschedule",
        poke_interval=600,
        timeout=10800,
    )

    @task
    def create_tables():
        from urbancart import warehouse

        with closing(_connection()) as conn:
            warehouse.create_tables(conn)

    @task
    def load_sales():
        from urbancart import files, transform, warehouse

        day = _business_date()
        landing = _landing_dir()
        catalog = transform.load_catalog(landing)
        paths = files.list_sales_files(landing, day)
        batches = {
            store: transform.read_sales_file(paths[store], day, catalog)
            for store in files.expected_stores(landing, day)
            if store in paths
        }
        with closing(_connection()) as conn:
            warehouse.load_sales(conn, day, batches)
        return {
            "business_date": day.isoformat(),
            "stores": len(batches),
            "rows_loaded": sum(len(batch.rows) for batch in batches.values()),
        }

    @task(retries=0)
    def check_quality():
        from urbancart import warehouse

        limit = float(Variable.get("urbancart_max_reject_rate", default="0.05"))
        with closing(_connection()) as conn:
            problems = warehouse.check_quality(conn, _business_date(), limit)
        if problems:
            raise AirflowFailException(", ".join(problems))

    @task
    def build_daily_summary():
        from urbancart import warehouse

        with closing(_connection()) as conn:
            warehouse.build_daily_summary(conn, _business_date())

    @task
    def write_report():
        import json
        from urbancart import files, report

        day = _business_date()
        landing = _landing_dir()
        expected = files.expected_stores(landing, day)
        paths = files.list_sales_files(landing, day)
        with closing(_connection()) as conn:
            data = report.build_report(conn, day, expected, paths)

        directory = Path(Variable.get("urbancart_reports_dir", default="/opt/airflow/reports"))
        directory.mkdir(parents=True, exist_ok=True)
        output = directory / f"{day.isoformat()}.json"
        output.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    chain(
        [wait_for_sales, create_tables()],
        load_sales(),
        check_quality(),
        build_daily_summary(),
        write_report(),
    )
