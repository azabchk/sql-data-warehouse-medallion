"""Run the real-data medallion pipeline (UCI Online Retail II).

Separate database (warehouse_real) and separate make targets, so the
synthetic demo is never touched. Silver loads incrementally in two
invoice-date batches (year 1, then year 2 from the watermark), which
also keeps the two Excel sheets' December-2010 overlap inside one
batch where exact-duplicate detection removes the double count.

Usage:
    python3 scripts/download_real_data.py   # once, ~46 MB
    python3 scripts/run_real_pipeline.py
"""
import json
import os
import time
import uuid
from pathlib import Path

import psycopg2

ROOT = Path(__file__).resolve().parent.parent
REAL_URL = os.environ.get(
    "REAL_DATABASE_URL", "postgresql://warehouse:warehouse@localhost:5434/warehouse_real")
CSV_PATH = ROOT / "data" / "real" / "bronze_invoice_lines.csv"
BATCHES = [("2009-01-01", "2010-12-01"), ("2010-12-01", "2012-01-01")]


def ensure_database():
    admin_url = REAL_URL.rsplit("/", 1)[0] + "/postgres"
    db_name = REAL_URL.rsplit("/", 1)[1]
    conn = psycopg2.connect(admin_url)
    conn.autocommit = True
    with conn.cursor() as cur:
        cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (db_name,))
        if not cur.fetchone():
            cur.execute(f'CREATE DATABASE "{db_name}"')
    conn.close()


def run_sql_file(cur, path):
    print(f">> {path.relative_to(ROOT)}")
    cur.execute(path.read_text(encoding="utf-8"))


def scalar(cur, sql):
    cur.execute(sql)
    return cur.fetchone()[0]


def collect_stats(cur, runtime_s):
    stats = {"runtime_seconds": round(runtime_s, 1)}
    stats["bronze_rows"] = scalar(cur, "SELECT count(*) FROM bronze.invoice_lines")
    stats["bronze_by_sheet"] = dict(_rows(cur, """
        SELECT source_sheet, count(*) FROM bronze.invoice_lines GROUP BY 1"""))
    stats["silver_rows"] = scalar(cur, "SELECT count(*) FROM silver.invoice_lines")
    stats["quarantined_rows"] = scalar(
        cur, "SELECT count(*) FROM quarantine.rejected_rows")
    stats["quarantine_by_reason"] = {
        reason: {"rows": rows, "value_gbp": float(value or 0)}
        for reason, rows, value in _rows(cur, """
            SELECT reason, count(*),
                   sum((payload->>'quantity')::numeric
                       * (payload->>'price')::numeric)
            FROM quarantine.rejected_rows
            WHERE payload->>'quantity' ~ '^-?[0-9]+$'
              AND payload->>'price' ~ '^-?[0-9]+(\\.[0-9]+)?$'
            GROUP BY 1 ORDER BY 2 DESC""")}
    stats["gold_customers"] = scalar(
        cur, "SELECT count(*) - 1 FROM gold.dim_customers")  # minus Unknown/Guest
    stats["gold_products"] = scalar(cur, "SELECT count(*) FROM gold.dim_products")
    stats["fact_sales_rows"] = scalar(cur, "SELECT count(*) FROM gold.fact_sales")
    stats["fact_returns_rows"] = scalar(cur, "SELECT count(*) FROM gold.fact_returns")
    stats["gross_revenue_gbp"] = float(scalar(
        cur, "SELECT coalesce(sum(line_amount), 0) FROM gold.fact_sales"))
    stats["returns_value_gbp"] = float(scalar(
        cur, "SELECT coalesce(sum(line_amount), 0) FROM gold.fact_returns"))
    stats["net_revenue_gbp"] = round(
        stats["gross_revenue_gbp"] + stats["returns_value_gbp"], 2)
    stats["unknown_customer_rows"] = scalar(cur, """
        SELECT count(*) FROM gold.fact_invoice_lines WHERE customer_key = -1""")
    stats["unknown_customer_net_gbp"] = float(scalar(cur, """
        SELECT coalesce(sum(line_amount), 0) FROM gold.fact_invoice_lines
        WHERE customer_key = -1"""))
    stats["zero_price_rows"] = scalar(cur, """
        SELECT count(*) FROM silver.invoice_lines WHERE is_zero_price""")
    stats["missing_description_rows"] = scalar(cur, """
        SELECT count(*) FROM silver.invoice_lines WHERE description IS NULL""")
    cur.execute("SELECT min(invoice_date), max(invoice_date) FROM silver.invoice_lines")
    lo, hi = cur.fetchone()
    stats["date_range"] = [str(lo), str(hi)]
    stats["audit_batches"] = [
        {"rows_read": r, "rows_loaded": loaded, "rows_rejected": rejected}
        for r, loaded, rejected in reversed(_rows(cur, """
            SELECT rows_read, rows_loaded, rows_rejected FROM audit.load_runs
            WHERE layer = 'silver' ORDER BY run_id DESC LIMIT 2"""))]
    check_row_accounting(stats)
    return stats


def check_row_accounting(stats):
    """Row-accounting invariant, asserted on every real run:
    bronze = silver + quarantine and silver = sales + returns.
    Breaking it raises, so a silent row loss fails the pipeline."""
    if stats["bronze_rows"] != stats["silver_rows"] + stats["quarantined_rows"]:
        raise AssertionError("bronze != silver + quarantine")
    if stats["silver_rows"] != stats["fact_sales_rows"] + stats["fact_returns_rows"]:
        raise AssertionError("silver != fact_sales + fact_returns")


def _rows(cur, sql):
    cur.execute(sql)
    return cur.fetchall()


def main():
    if not CSV_PATH.exists():
        raise SystemExit(
            f"{CSV_PATH} missing. Run: python3 scripts/download_real_data.py")
    started = time.time()
    ensure_database()
    conn = psycopg2.connect(REAL_URL)
    conn.autocommit = True
    batch_id = str(uuid.uuid4())
    with conn.cursor() as cur:
        run_sql_file(cur, ROOT / "sql" / "real" / "01_ddl_real.sql")
        print(">> bronze COPY")
        cur.execute("""
            CREATE TEMP TABLE stage (
                invoice TEXT, stock_code TEXT, description TEXT, quantity TEXT,
                invoice_date TEXT, price TEXT, customer_id TEXT, country TEXT,
                source_sheet TEXT, row_number BIGINT)""")
        with open(CSV_PATH, encoding="utf-8") as fh:
            cur.copy_expert(
                "COPY stage FROM STDIN WITH (FORMAT csv, HEADER true)", fh)
        cur.execute("""
            INSERT INTO bronze.invoice_lines
            SELECT invoice, stock_code, description, quantity, invoice_date,
                   price, customer_id, country, source_sheet, %s, now(), row_number
            FROM stage""", (batch_id,))
        run_sql_file(cur, ROOT / "sql" / "real" / "02_load_silver_real.sql")
        for p_from, p_to in BATCHES:
            print(f">> silver incremental batch {p_from} .. {p_to}")
            cur.execute("CALL silver.load_invoice_lines(%s, %s)", (p_from, p_to))
        run_sql_file(cur, ROOT / "sql" / "real" / "03_gold_real.sql")
        run_sql_file(cur, ROOT / "sql" / "real" / "04_roles.sql")
        stats = collect_stats(cur, time.time() - started)
    conn.close()
    out = ROOT / "reports" / "real_data_stats.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(stats, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(stats, indent=2))
    print("Real-data pipeline finished; reconciliation gates passed.")


if __name__ == "__main__":
    main()
