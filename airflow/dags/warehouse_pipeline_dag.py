"""Airflow DAG for the medallion warehouse pipeline (optional, v2).

The core pipeline stays runnable without Airflow
(./scripts/run_pipeline.sh). This DAG adds scheduling, retries, and a
parameterised backfill for teams that run Airflow:

    docker compose --profile airflow up airflow   # standalone UI + scheduler
    # or copy this file into an existing Airflow deployment's dags folder

Connection: set WAREHOUSE_DATABASE_URL (default: the Compose warehouse
service). Tasks shell out to psql with ON_ERROR_STOP, so any SQL failure
fails the task and triggers retries; the quality gate task fails the run
if any data-quality check fails.
"""
import os
from datetime import UTC, datetime, timedelta

from airflow.models.param import Param
from airflow.operators.bash import BashOperator

from airflow import DAG

DATABASE_URL = os.environ.get(
    "WAREHOUSE_DATABASE_URL",
    "postgresql://warehouse:warehouse@warehouse:5432/warehouse")
PROJECT_DIR = os.environ.get("WAREHOUSE_PROJECT_DIR", "/project")


def psql_task(task_id: str, sql_file: str) -> BashOperator:
    return BashOperator(
        task_id=task_id,
        bash_command=(
            f"cd {PROJECT_DIR} && psql '{DATABASE_URL}' "
            f"-v ON_ERROR_STOP=1 -f {sql_file}"),
    )


with DAG(
    dag_id="sql_data_warehouse_medallion",
    description="Bronze -> silver -> gold medallion load with quality gate",
    schedule="@daily",
    start_date=datetime(2026, 1, 1, tzinfo=UTC),
    catchup=False,
    default_args={
        "owner": "data-engineering",
        "retries": 2,
        "retry_delay": timedelta(minutes=5),
    },
    params={
        "backfill_start": Param(
            None, type=["null", "string"], format="date",
            description="Optional backfill range start (YYYY-MM-DD). "
                        "Leave empty for the normal daily load."),
        "backfill_end": Param(
            None, type=["null", "string"], format="date",
            description="Optional backfill range end (YYYY-MM-DD)."),
    },
    tags=["warehouse", "medallion", "postgresql"],
) as dag:
    validate_contracts = BashOperator(
        task_id="validate_contracts",
        bash_command=f"cd {PROJECT_DIR} && python3 scripts/validate_contracts.py",
    )
    init_schemas = psql_task("init_schemas", "sql/00_init_schemas.sql")
    bronze_ddl = psql_task("bronze_ddl", "sql/bronze/01_ddl_bronze.sql")
    bronze_load = psql_task("bronze_load", "sql/bronze/02_load_bronze.sql")
    silver_ddl = psql_task("silver_ddl", "sql/silver/01_ddl_silver.sql")
    silver_load = psql_task("silver_load", "sql/silver/02_load_silver.sql")
    backfill_ddl = psql_task("backfill_ddl", "sql/silver/03_backfill.sql")
    gold_build = psql_task("gold_build", "sql/gold/01_ddl_gold.sql")
    observability = psql_task(
        "observability_views", "sql/observability/01_observability_views.sql")
    quality_gate = BashOperator(
        task_id="quality_gate",
        bash_command=(
            f"cd {PROJECT_DIR} && DATABASE_URL='{DATABASE_URL}' "
            "python3 scripts/run_quality_checks.py && "
            f"DATABASE_URL='{DATABASE_URL}' "
            "python3 scripts/defect_report.py"),
    )
    report = BashOperator(
        task_id="observability_report",
        bash_command=(
            f"cd {PROJECT_DIR} && DATABASE_URL='{DATABASE_URL}' "
            "python3 scripts/observability_report.py"),
    )
    # Optional parameterised backfill: runs only when both params are set
    # at trigger time; otherwise the task succeeds as a no-op echo.
    backfill = BashOperator(
        task_id="backfill_sales_range",
        bash_command=(
            "{% if params.backfill_start and params.backfill_end %}"
            f"psql '{DATABASE_URL}' -v ON_ERROR_STOP=1 -c "
            "\"CALL silver.backfill_sales("
            "'{{ params.backfill_start }}'::DATE, "
            "'{{ params.backfill_end }}'::DATE)\""
            "{% else %}echo 'no backfill range given; skipping'{% endif %}"),
    )

    (validate_contracts >> init_schemas >> bronze_ddl >> bronze_load
     >> silver_ddl >> silver_load >> backfill_ddl >> gold_build
     >> observability >> quality_gate >> report)
    silver_load >> backfill
