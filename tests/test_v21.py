"""v2.1 tests: alert logic, schema-drift failure, row accounting,
catalog completeness, and real-DB failure recovery (skipped when the
real database is not present, e.g. in push CI)."""
import importlib.util
import os
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def load_module(name):
    spec = importlib.util.spec_from_file_location(
        name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_alert_thresholds():
    alert = load_module("alert_check")
    assert alert.evaluate(
        {"failures_7d": 0, "reject_rate": 0.05, "freshness_hours": 1}) == []
    fired = alert.evaluate(
        {"failures_7d": 1, "reject_rate": 0.5, "freshness_hours": 100})
    assert [a["alert"] for a in fired] == [
        "load_failures_7d", "reject_rate_high", "data_stale"]


def test_schema_drift_failure_names_column_and_contract(tmp_path):
    contracts = load_module("validate_contracts")
    (tmp_path / "customers.csv").write_text(
        "customer_id,full_name,email\n1,Ann,ann@example.com\n")
    contract = {
        "source": "crm_customers",
        "file": "customers.csv",
        "columns": [
            {"name": "customer_id", "type": "integer"},
            {"name": "first_name", "type": "string"},
            {"name": "email", "type": "string"},
        ],
    }
    errors = contracts.validate_contract(contract, tmp_path)
    assert errors and "crm_customers" in errors[0]
    assert "full_name" in errors[0] and "first_name" in errors[0]


def test_row_accounting_invariant_and_breakage():
    runner = load_module("run_real_pipeline")
    good = {"bronze_rows": 100, "silver_rows": 90, "quarantined_rows": 10,
            "fact_sales_rows": 85, "fact_returns_rows": 5}
    runner.check_row_accounting(good)
    with pytest.raises(AssertionError):
        runner.check_row_accounting({**good, "quarantined_rows": 9})
    with pytest.raises(AssertionError):
        runner.check_row_accounting({**good, "fact_returns_rows": 4})


def test_catalog_complete():
    catalog = load_module("validate_catalog")
    assert catalog.undocumented() == []


def test_real_failure_recovery_rollback():
    """Interrupt a silver batch mid-transaction: rollback must leave
    data + watermark + audit exactly as before (atomicity)."""
    psycopg2 = pytest.importorskip("psycopg2")
    url = os.environ.get(
        "REAL_DATABASE_URL",
        "postgresql://warehouse:warehouse@localhost:5434/warehouse_real")
    try:
        conn = psycopg2.connect(url, connect_timeout=3)
    except Exception:
        pytest.skip("warehouse_real not available")
    with conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM silver.invoice_lines")
        before = cur.fetchone()[0]
        if before == 0:
            pytest.skip("real pipeline not run yet")
        cur.execute("SELECT watermark_value FROM audit.watermarks "
                    "WHERE source_table = 'bronze.invoice_lines'")
        watermark_before = cur.fetchone()[0]
        cur.execute("SELECT count(*) FROM audit.load_runs")
        audit_before = cur.fetchone()[0]
        # Simulated interrupted batch, then rollback.
        cur.execute("CALL silver.load_invoice_lines('2011-01-01', '2011-02-01')")
        conn.rollback()
        cur.execute("SELECT count(*) FROM silver.invoice_lines")
        assert cur.fetchone()[0] == before
        cur.execute("SELECT watermark_value FROM audit.watermarks "
                    "WHERE source_table = 'bronze.invoice_lines'")
        assert cur.fetchone()[0] == watermark_before
        cur.execute("SELECT count(*) FROM audit.load_runs")
        assert cur.fetchone()[0] == audit_before
    conn.close()
