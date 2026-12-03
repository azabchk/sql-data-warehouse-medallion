"""Integration tests against a loaded warehouse.

Run the pipeline first (./scripts/run_pipeline.sh), then:
    DATABASE_URL=postgresql://warehouse:warehouse@localhost:5434/warehouse pytest
"""
import os

import psycopg2
import pytest

DEFAULT_URL = "postgresql://warehouse:warehouse@localhost:5434/warehouse"


@pytest.fixture(scope="module")
def conn():
    connection = psycopg2.connect(os.environ.get("DATABASE_URL", DEFAULT_URL))
    yield connection
    connection.close()


def scalar(conn, sql):
    with conn.cursor() as cur:
        cur.execute(sql)
        return cur.fetchone()[0]


def test_bronze_loaded(conn):
    assert scalar(conn, "SELECT count(*) FROM bronze.crm_customers") == 1035
    assert scalar(conn, "SELECT count(*) FROM bronze.crm_sales") == 5130


def test_silver_customers_deduped(conn):
    assert scalar(conn, "SELECT count(*) FROM silver.crm_customers") == 1000
    assert scalar(conn, """
        SELECT count(*) FROM (
            SELECT customer_id FROM silver.crm_customers
            GROUP BY customer_id HAVING count(*) > 1) d""") == 0


def test_silver_sales_clean(conn):
    # 5000 base rows survive; duplicates and orphans are removed.
    assert scalar(conn, "SELECT count(*) FROM silver.crm_sales") == 5000
    assert scalar(conn, """
        SELECT count(*) FROM silver.crm_sales
        WHERE sales_amount <> quantity * price""") == 0


def test_gold_star_schema_counts(conn):
    assert scalar(conn, "SELECT count(*) FROM gold.dim_customers") == 1000
    assert scalar(conn, "SELECT count(*) FROM gold.dim_products") == 120
    assert scalar(conn, "SELECT count(*) FROM gold.fact_sales") == 5000


def test_gold_fact_referential_integrity(conn):
    assert scalar(conn, """
        SELECT count(*) FROM gold.fact_sales f
        LEFT JOIN gold.dim_customers c ON c.customer_key = f.customer_key
        LEFT JOIN gold.dim_products p ON p.product_key = f.product_key
        WHERE c.customer_key IS NULL OR p.product_key IS NULL""") == 0


def test_gold_revenue_positive(conn):
    assert scalar(conn, "SELECT sum(sales_amount) FROM gold.fact_sales") > 0


def test_quarantine_captures_rejects_with_reasons(conn):
    assert scalar(conn, "SELECT count(*) FROM quarantine.rejected_rows") == 210
    assert scalar(conn, """
        SELECT count(*) FROM quarantine.rejected_rows
        WHERE reason IN ('orphan_customer', 'orphan_product')""") == 80
    assert scalar(conn, """
        SELECT count(*) FROM quarantine.rejected_rows
        WHERE reason IS NULL OR payload IS NULL""") == 0


def test_audit_log_records_loads(conn):
    assert scalar(conn, """
        SELECT count(*) FROM audit.load_runs WHERE status = 'success'""") >= 16
    assert scalar(conn, """
        SELECT rows_rejected FROM audit.load_runs
        WHERE table_name = 'silver.crm_sales'
        ORDER BY run_id DESC LIMIT 1""") == 130


def test_reconciliation_bronze_to_gold(conn):
    bronze = scalar(conn, "SELECT count(*) FROM bronze.crm_sales")
    rejected = scalar(conn, """
        SELECT count(*) FROM quarantine.rejected_rows
        WHERE source_table = 'bronze.crm_sales'""")
    gold = scalar(conn, "SELECT count(*) FROM gold.fact_sales")
    assert bronze - rejected == gold


def test_load_silver_idempotent(conn):
    before = scalar(conn, "SELECT count(*) FROM silver.crm_sales")
    with conn.cursor() as cur:
        cur.execute("CALL silver.load_silver()")
        cur.execute("CALL silver.load_silver()")
    after = scalar(conn, "SELECT count(*) FROM silver.crm_sales")
    customers = scalar(conn, "SELECT count(*) FROM silver.crm_customers")
    quarantine = scalar(conn, "SELECT count(*) FROM quarantine.rejected_rows")
    conn.rollback()
    assert before == after == 5000
    assert customers == 1000
    assert quarantine == 210


def test_incremental_load_with_watermark(conn):
    with conn.cursor() as cur:
        cur.execute("""
            INSERT INTO bronze.crm_sales VALUES
            ('SO777777', 'PRD-001', '10001', '20260101', '20260104',
             '20260111', '200', '2', '100')""")
        cur.execute("CALL silver.load_sales_incremental()")
    loaded = scalar(conn, """
        SELECT count(*) FROM silver.crm_sales WHERE order_number = 'SO777777'""")
    with conn.cursor() as cur:
        cur.execute("CALL silver.load_sales_incremental()")
    total = scalar(conn, "SELECT count(*) FROM silver.crm_sales")
    conn.rollback()
    assert loaded == 1
    assert total == 5001  # second incremental run adds nothing


def test_scd2_customer_history(conn):
    assert scalar(conn, """
        SELECT count(*) FROM gold.dim_customers_history WHERE is_current""") == 1000
    with conn.cursor() as cur:
        cur.execute("""
            UPDATE silver.erp_customer_locations
               SET country = 'Egypt' WHERE customer_id = 10001""")
        cur.execute("CALL gold.load_dim_customers_scd2()")
    versions = scalar(conn, """
        SELECT count(*) FROM gold.dim_customers_history
        WHERE customer_id = 10001""")
    current = scalar(conn, """
        SELECT count(*) FROM gold.dim_customers_history
        WHERE customer_id = 10001 AND is_current AND country = 'Egypt'""")
    conn.rollback()
    assert versions == 2
    assert current == 1
