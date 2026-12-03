"""v2 tests: backfill, late data, transactional safety, schema evolution,
SCD2 multi-change, contracts, Airflow DAG, analytics, observability.

DB tests run against a loaded warehouse (./scripts/run_pipeline.sh) and
roll back their mutations. Contract/DAG tests are pure unit tests.
"""
import csv
import importlib.util
import os
import sys
import types
from pathlib import Path

import psycopg2
import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from validate_contracts import validate_contract  # noqa: E402

DEFAULT_URL = "postgresql://warehouse:warehouse@localhost:5434/warehouse"


@pytest.fixture(scope="module")
def conn():
    connection = psycopg2.connect(os.environ.get("DATABASE_URL", DEFAULT_URL))
    yield connection
    connection.close()


def scalar(conn, sql, params=None):
    with conn.cursor() as cur:
        cur.execute(sql, params or ())
        return cur.fetchone()[0]


# ---------------------------------------------------------------- SCD2
def test_scd2_customer_changing_twice(conn):
    with conn.cursor() as cur:
        for country in ("Egypt", "France"):
            cur.execute(
                "UPDATE silver.erp_customer_locations SET country = %s "
                "WHERE customer_id = 10001", (country,))
            cur.execute("CALL gold.load_dim_customers_scd2()")
    versions = scalar(conn, """
        SELECT count(*) FROM gold.dim_customers_history
        WHERE customer_id = 10001""")
    current = scalar(conn, """
        SELECT count(*) FROM gold.dim_customers_history
        WHERE customer_id = 10001 AND is_current AND country = 'France'""")
    overlaps = scalar(conn, """
        SELECT count(*) FROM gold.dim_customers_history a
        JOIN gold.dim_customers_history b
          ON a.customer_id = b.customer_id
         AND a.customer_history_key < b.customer_history_key
        WHERE a.customer_id = 10001
          AND a.effective_from < coalesce(b.effective_to, 'infinity')
          AND b.effective_from < coalesce(a.effective_to, 'infinity')""")
    conn.rollback()
    assert versions == 3  # bootstrap + Egypt + France
    assert current == 1
    assert overlaps == 0


def test_scd2_no_change_no_new_version(conn):
    with conn.cursor() as cur:
        cur.execute("CALL gold.load_dim_customers_scd2()")
        cur.execute("CALL gold.load_dim_customers_scd2()")
    total = scalar(conn, "SELECT count(*) FROM gold.dim_customers_history")
    conn.rollback()
    assert total == 1000


# ------------------------------------------------- late data + backfill
def test_late_arriving_row_needs_backfill(conn):
    """A bronze row dated below the watermark is invisible to the
    incremental load; backfill_sales picks it up exactly once."""
    with conn.cursor() as cur:
        cur.execute("""
            INSERT INTO bronze.crm_sales VALUES
            ('SO888888', 'PRD-001', '10001', '20240115', '20240118',
             '20240125', '300', '3', '100')""")
        cur.execute("CALL silver.load_sales_incremental()")
    after_incremental = scalar(conn, """
        SELECT count(*) FROM silver.crm_sales
        WHERE order_number = 'SO888888'""")
    with conn.cursor() as cur:
        cur.execute(
            "CALL silver.backfill_sales(DATE '2024-01-01', DATE '2024-01-31')")
        cur.execute(
            "CALL silver.backfill_sales(DATE '2024-01-01', DATE '2024-01-31')")
    after_backfill = scalar(conn, """
        SELECT count(*) FROM silver.crm_sales
        WHERE order_number = 'SO888888'""")
    conn.rollback()
    assert after_incremental == 0
    assert after_backfill == 1  # second backfill adds no duplicate


def test_backfill_idempotent_and_repairs(conn):
    before = scalar(conn, """
        SELECT coalesce(sum(sales_amount), 0) FROM silver.crm_sales
        WHERE order_date BETWEEN DATE '2024-06-01' AND DATE '2024-06-30'""")
    with conn.cursor() as cur:
        # Corrupt silver inside the range; backfill must rebuild from bronze.
        cur.execute("""
            UPDATE silver.crm_sales SET sales_amount = 1
            WHERE order_date BETWEEN DATE '2024-06-01' AND DATE '2024-06-30'""")
        cur.execute(
            "CALL silver.backfill_sales(DATE '2024-06-01', DATE '2024-06-30')")
        cur.execute(
            "CALL silver.backfill_sales(DATE '2024-06-01', DATE '2024-06-30')")
    after = scalar(conn, """
        SELECT coalesce(sum(sales_amount), 0) FROM silver.crm_sales
        WHERE order_date BETWEEN DATE '2024-06-01' AND DATE '2024-06-30'""")
    conn.rollback()
    assert before == after > 0


def test_backfill_rejects_invalid_range(conn):
    with pytest.raises(psycopg2.errors.RaiseException), conn.cursor() as cur:
        cur.execute(
            "CALL silver.backfill_sales(DATE '2024-02-01', "
            "DATE '2024-01-01')")
    conn.rollback()


# ------------------------------------------- transactional safety / rules
def test_failed_run_rolls_back_watermark_and_data(conn):
    """Procedures contain no COMMIT: a caller-side failure rolls back
    both the loaded rows and the watermark advance."""
    watermark_before = scalar(conn, """
        SELECT watermark_value FROM audit.watermarks
        WHERE source_table = 'bronze.crm_sales'""")
    with conn.cursor() as cur:
        cur.execute("""
            INSERT INTO bronze.crm_sales VALUES
            ('SO999999', 'PRD-001', '10001', '20260101', '20260104',
             '20260111', '200', '2', '100')""")
        cur.execute("CALL silver.load_sales_incremental()")
    loaded_inside_txn = scalar(conn, """
        SELECT count(*) FROM silver.crm_sales
        WHERE order_number = 'SO999999'""")
    conn.rollback()  # simulate the caller failing after the load
    watermark_after = scalar(conn, """
        SELECT watermark_value FROM audit.watermarks
        WHERE source_table = 'bronze.crm_sales'""")
    loaded_after = scalar(conn, """
        SELECT count(*) FROM silver.crm_sales
        WHERE order_number = 'SO999999'""")
    assert loaded_inside_txn == 1
    assert loaded_after == 0
    assert watermark_after == watermark_before


def test_future_dated_row_quarantined_watermark_not_poisoned(conn):
    watermark_before = scalar(conn, """
        SELECT watermark_value FROM audit.watermarks
        WHERE source_table = 'bronze.crm_sales'""")
    with conn.cursor() as cur:
        cur.execute("""
            INSERT INTO bronze.crm_sales VALUES
            ('SO777001', 'PRD-001', '10001', '20990101', '20990104',
             '20990111', '200', '2', '100'),
            ('SO777002', 'PRD-001', '10001', '20260102', '20260105',
             '20260112', '200', '2', '100')""")
        cur.execute("CALL silver.load_sales_incremental()")
    quarantined = scalar(conn, """
        SELECT count(*) FROM quarantine.rejected_rows
        WHERE business_key = 'SO777001' AND reason = 'future_order_date'""")
    loaded = scalar(conn, """
        SELECT count(*) FROM silver.crm_sales
        WHERE order_number = 'SO777002'""")
    watermark_after = scalar(conn, """
        SELECT watermark_value FROM audit.watermarks
        WHERE source_table = 'bronze.crm_sales'""")
    conn.rollback()
    assert quarantined == 1
    assert loaded == 1
    assert watermark_before < watermark_after
    assert watermark_after.isoformat() == "2026-01-02"


def test_non_numeric_ids_quarantined_not_crash(conn):
    with conn.cursor() as cur:
        cur.execute("""
            INSERT INTO bronze.crm_customers VALUES
            ('ABC-123', 'Bad', 'Id', '', 'M', 'S', '20240101')""")
        cur.execute("CALL silver.load_silver()")
    quarantined = scalar(conn, """
        SELECT count(*) FROM quarantine.rejected_rows
        WHERE source_table = 'bronze.crm_customers'
          AND reason = 'invalid_customer_id'""")
    customers = scalar(conn, "SELECT count(*) FROM silver.crm_customers")
    conn.rollback()
    assert quarantined == 1
    assert customers == 1000


def test_invalid_quantity_quarantined(conn):
    with conn.cursor() as cur:
        cur.execute("""
            INSERT INTO bronze.crm_sales VALUES
            ('SO777003', 'PRD-001', '10001', '20260103', '20260106',
             '20260113', '200', '-2', '100')""")
        cur.execute("CALL silver.load_sales_incremental()")
    quarantined = scalar(conn, """
        SELECT count(*) FROM quarantine.rejected_rows
        WHERE business_key = 'SO777003' AND reason = 'invalid_quantity'""")
    conn.rollback()
    assert quarantined == 1


def test_schema_evolution_extra_bronze_column(conn):
    """A new source column landing in bronze must not break silver."""
    with conn.cursor() as cur:
        cur.execute(
            "ALTER TABLE bronze.crm_sales ADD COLUMN source_system TEXT")
        cur.execute("CALL silver.load_silver()")
    sales = scalar(conn, "SELECT count(*) FROM silver.crm_sales")
    conn.rollback()
    assert sales == 5000


# ------------------------------------------------------- observability
def test_observability_views(conn):
    layers = scalar(conn, "SELECT count(*) FROM audit.pipeline_metrics")
    lag = scalar(conn, "SELECT watermark_lag_days FROM audit.data_freshness")
    latest = scalar(conn, "SELECT count(*) FROM audit.latest_loads")
    assert layers >= 3
    assert lag == 0  # watermark seeded at newest bronze order date
    assert latest >= 10


def test_analytics_queries_execute(conn):
    files = sorted((ROOT / "sql" / "analytics").glob("*.sql"))
    assert len(files) == 6
    for f in files:
        with conn.cursor() as cur:
            cur.execute(f.read_text(encoding="utf-8"))
            rows = cur.fetchall()
        assert rows, f.name
    conn.rollback()


# ------------------------------------------------------------ contracts
def test_all_contracts_pass_on_demo_data():
    for cf in sorted((ROOT / "contracts").glob("*.yml")):
        contract = yaml.safe_load(cf.read_text(encoding="utf-8"))
        assert validate_contract(contract, ROOT) == [], cf.name


def test_contract_detects_schema_drift(tmp_path):
    contract = yaml.safe_load(
        (ROOT / "contracts" / "crm_customers.yml").read_text())
    target = tmp_path / contract["file"]
    target.parent.mkdir(parents=True)
    rows = list(csv.reader((ROOT / contract["file"]).open()))
    rows[0][0] = "customer_identifier"  # renamed column = drift
    with target.open("w", newline="") as f:
        csv.writer(f).writerows(rows)
    errors = validate_contract(contract, tmp_path)
    assert errors and "schema drift" in errors[0]


def test_contract_detects_bad_accepted_value(tmp_path):
    contract = yaml.safe_load(
        (ROOT / "contracts" / "crm_customers.yml").read_text())
    target = tmp_path / contract["file"]
    target.parent.mkdir(parents=True)
    rows = list(csv.reader((ROOT / contract["file"]).open()))
    rows[1][4] = "X"  # gender outside accepted_values
    with target.open("w", newline="") as f:
        csv.writer(f).writerows(rows)
    errors = validate_contract(contract, tmp_path)
    assert any("accepted_values" in e for e in errors)


# -------------------------------------------------------------- Airflow
def test_airflow_dag_structure():
    """Import the DAG with stubbed airflow modules (no Airflow install
    needed) and assert schedule, retries, and task graph shape."""
    tasks = {}

    class FakeOperator:
        def __init__(self, task_id=None, **kwargs):
            self.task_id = task_id
            tasks[task_id] = self

        def __rshift__(self, other):
            return other

    class FakeDAG:
        def __init__(self, dag_id=None, **kwargs):
            self.dag_id = dag_id
            self.kwargs = kwargs

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    airflow = types.ModuleType("airflow")
    airflow.DAG = FakeDAG
    models = types.ModuleType("airflow.models")
    param_mod = types.ModuleType("airflow.models.param")
    param_mod.Param = lambda *a, **k: (a, k)  # noqa: E731
    operators = types.ModuleType("airflow.operators")
    bash = types.ModuleType("airflow.operators.bash")
    bash.BashOperator = FakeOperator
    stubs = {"airflow": airflow, "airflow.models": models,
             "airflow.models.param": param_mod,
             "airflow.operators": operators,
             "airflow.operators.bash": bash}
    saved = {k: sys.modules.get(k) for k in stubs}
    sys.modules.update(stubs)
    try:
        spec = importlib.util.spec_from_file_location(
            "warehouse_dag",
            ROOT / "airflow" / "dags" / "warehouse_pipeline_dag.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    finally:
        for k, v in saved.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v
    assert module.dag.dag_id == "sql_data_warehouse_medallion"
    assert module.dag.kwargs["schedule"] == "@daily"
    assert module.dag.kwargs["default_args"]["retries"] == 2
    assert "backfill_start" in module.dag.kwargs["params"]
    expected = {"validate_contracts", "bronze_load", "silver_load",
                "gold_build", "quality_gate", "backfill_sales_range",
                "observability_report"}
    assert expected <= set(tasks)


# ------------------------------------------------- python entrypoints
def test_python_entrypoints_against_loaded_warehouse(conn):
    """Quality gate, defect report, observability report, and chart
    generation all succeed against the loaded demo warehouse."""
    import defect_report
    import generate_chart
    import observability_report
    import run_quality_checks

    assert run_quality_checks.main() == 0
    assert defect_report.main() == 0
    assert observability_report.main() == 0
    assert (ROOT / "reports" / "observability.html").exists()
    assert (ROOT / "reports" / "observability.md").exists()
    assert generate_chart.main() == 0
    assert (ROOT / "docs" / "assets" / "monthly_revenue.svg").exists()


def test_benchmark_and_holdout_generators(tmp_path):
    import benchmark_scale
    import holdout_evaluation

    stats = benchmark_scale.generate(tmp_path / "bench", 2000, 100, 10)
    assert stats["orphan_sales"] == 2
    assert (tmp_path / "bench" / "datasets" / "source_crm"
            / "sales.csv").exists()
    meta = holdout_evaluation.generate(tmp_path / "holdout")
    assert len(meta["clean_customer_ids"]) == 2000
    assert len(meta["clean_order_numbers"]) > 9000


def test_source_data_generator_is_deterministic():
    import json

    import generate_source_data

    generate_source_data.main()  # seeded: rewrites identical CSVs
    manifest = json.loads(
        (ROOT / "datasets" / "defect_manifest.json").read_text())
    assert sum(manifest.values()) == 414
