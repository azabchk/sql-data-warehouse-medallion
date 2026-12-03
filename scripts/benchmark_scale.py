#!/usr/bin/env python3
"""Scale benchmark: run the real pipeline on a large synthetic dataset.

Generates ~1M sales rows (configurable) into a temp dir, loads them into
a scratch database (warehouse_bench) with the exact sql/ files, times
each layer, then measures key analytical queries with EXPLAIN ANALYZE
before and after adding indexes. Writes docs/benchmarks.md with the
measured numbers and environment. The default demo dataset/database and
its verified numbers are never touched.

Usage: python3 scripts/benchmark_scale.py [--sales 1000000]
       [--customers 50000] [--products 500] [--keep-db]
"""
import argparse
import csv
import json
import platform
import random
import statistics
import sys
import tempfile
import time
from datetime import date, timedelta
from pathlib import Path

import psycopg2

sys.path.insert(0, str(Path(__file__).resolve().parent))
from warehouse_scratch import drop_database, recreate_database, run_pipeline

ROOT = Path(__file__).resolve().parents[1]
BENCH_DB = "warehouse_bench"
COUNTRIES = ["Germany", "United States", "Egypt", "Uzbekistan", "France",
             "United Kingdom"]
CATEGORIES = [("CAT-01", "Bikes", "Road Bikes"),
              ("CAT-02", "Bikes", "Mountain Bikes"),
              ("CAT-03", "Components", "Frames"),
              ("CAT-04", "Clothing", "Jerseys"),
              ("CAT-05", "Accessories", "Helmets")]

QUERIES = {
    "monthly_revenue": """
        SELECT date_trunc('month', order_date)::DATE, sum(sales_amount)
        FROM gold.fact_sales WHERE order_date IS NOT NULL
        GROUP BY 1 ORDER BY 1""",
    "top_products": """
        SELECT p.product_name, sum(f.sales_amount) AS revenue
        FROM gold.fact_sales f
        JOIN gold.dim_products p ON p.product_key = f.product_key
        GROUP BY p.product_name ORDER BY revenue DESC LIMIT 10""",
    "customer_history_lookup": """
        SELECT order_number, order_date, sales_amount
        FROM silver.crm_sales
        WHERE customer_id = 25000
          AND order_date BETWEEN DATE '2024-01-01' AND DATE '2024-12-31'
        ORDER BY order_date""",
    "country_revenue": """
        SELECT c.country, sum(f.sales_amount) AS revenue
        FROM gold.fact_sales f
        JOIN gold.dim_customers c ON c.customer_key = f.customer_key
        GROUP BY c.country ORDER BY revenue DESC""",
}

INDEXES = [
    "CREATE INDEX idx_bench_sales_customer_date "
    "ON silver.crm_sales (customer_id, order_date)",
    "CREATE INDEX idx_bench_sales_order_date "
    "ON silver.crm_sales (order_date)",
    "CREATE INDEX idx_bench_sales_product_key "
    "ON silver.crm_sales (product_key)",
]


def generate(workdir: Path, n_sales: int, n_customers: int,
             n_products: int) -> dict:
    """Write large synthetic CSVs; ~0.2% orphans/duplicates included."""
    rng = random.Random(7)
    crm = workdir / "datasets" / "source_crm"
    erp = workdir / "datasets" / "source_erp"
    crm.mkdir(parents=True)
    erp.mkdir(parents=True)
    stats = {"orphan_sales": 0, "duplicate_sales": 0}

    with (crm / "customers.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["customer_id", "first_name", "last_name", "email",
                    "gender", "marital_status", "created_date"])
        for i in range(n_customers):
            cid = 10001 + i
            w.writerow([cid, f"First{i}", f"Last{i}",
                        f"user{cid}@example.com",
                        rng.choice(["M", "F"]), rng.choice(["S", "M"]),
                        "20200101"])
    prices = {}
    with (crm / "products.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["product_id", "product_key", "product_name",
                    "category_id", "cost", "product_line", "start_date",
                    "end_date"])
        for i in range(n_products):
            key = f"PRD-{i + 1:04d}"
            cost = round(rng.uniform(10, 2500), 2)
            prices[key] = round(cost * 1.6, 2)
            w.writerow([i + 1, key, f"Product {i + 1}",
                        CATEGORIES[i % len(CATEGORIES)][0], cost, "R",
                        "20200101", ""])
    keys = list(prices)
    base = date(2023, 1, 1)
    with (crm / "sales.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["order_number", "product_key", "customer_id",
                    "order_date", "ship_date", "due_date", "sales_amount",
                    "quantity", "price"])
        prev = None
        for i in range(n_sales):
            cid = 10001 + rng.randrange(n_customers)
            if i % 1000 == 999:  # 0.1% orphan customers
                cid = 999999999
                stats["orphan_sales"] += 1
            key = rng.choice(keys)
            qty = rng.randint(1, 5)
            price = prices[key]
            odate = base + timedelta(days=rng.randrange(0, 1000))
            row = [f"SO{1000000 + i}", key, cid,
                   odate.strftime("%Y%m%d"),
                   (odate + timedelta(days=3)).strftime("%Y%m%d"),
                   (odate + timedelta(days=10)).strftime("%Y%m%d"),
                   round(qty * price, 2), qty, price]
            w.writerow(row)
            if i % 1000 == 500 and prev is not None:  # 0.1% duplicates
                w.writerow(prev)
                stats["duplicate_sales"] += 1
            prev = row
    with (erp / "customer_locations.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["customer_id", "country"])
        for i in range(n_customers):
            w.writerow([10001 + i, COUNTRIES[i % len(COUNTRIES)]])
    with (erp / "customer_demographics.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["customer_id", "birth_date", "gender"])
        for i in range(n_customers):
            w.writerow([10001 + i, "19900101", "M" if i % 2 else "F"])
    with (erp / "product_categories.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["category_id", "category", "subcategory",
                    "maintenance_required"])
        for cat in CATEGORIES:
            w.writerow([*cat, "Yes"])
    return stats


def explain_ms(cur, sql: str, runs: int = 3) -> float:
    """Median EXPLAIN ANALYZE execution time in milliseconds."""
    times = []
    for _ in range(runs):
        cur.execute(f"EXPLAIN (ANALYZE, FORMAT JSON) {sql}")
        plan = cur.fetchone()[0][0]
        times.append(plan["Execution Time"])
    return statistics.median(times)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sales", type=int, default=1_000_000)
    parser.add_argument("--customers", type=int, default=50_000)
    parser.add_argument("--products", type=int, default=500)
    parser.add_argument("--keep-db", action="store_true")
    args = parser.parse_args()

    with tempfile.TemporaryDirectory(prefix="warehouse-bench-") as tmp:
        workdir = Path(tmp)
        t0 = time.perf_counter()
        stats = generate(workdir, args.sales, args.customers, args.products)
        gen_s = time.perf_counter() - t0
        print(f"generated {args.sales:,} sales rows in {gen_s:.1f}s "
              f"(orphans {stats['orphan_sales']}, "
              f"duplicates {stats['duplicate_sales']})")

        url = recreate_database(BENCH_DB)
        timings = run_pipeline(url, workdir)
        print("layer timings:", {k: round(v, 2) for k, v in timings.items()})

        conn = psycopg2.connect(url)
        conn.autocommit = True
        with conn.cursor() as cur:
            cur.execute("SELECT version()")
            pg_version = cur.fetchone()[0]
            counts = {}
            for tbl in ["bronze.crm_sales", "silver.crm_sales",
                        "gold.fact_sales", "quarantine.rejected_rows"]:
                cur.execute(f"SELECT count(*) FROM {tbl}")
                counts[tbl] = cur.fetchone()[0]
            cur.execute("ANALYZE silver.crm_sales")
            before = {name: explain_ms(cur, sql)
                      for name, sql in QUERIES.items()}
            for ddl in INDEXES:
                cur.execute(ddl)
            cur.execute("ANALYZE silver.crm_sales")
            after = {name: explain_ms(cur, sql)
                     for name, sql in QUERIES.items()}
            # Capture one representative plan for the doc.
            cur.execute("EXPLAIN (ANALYZE, COSTS OFF) "
                        + QUERIES["customer_history_lookup"])
            plan_text = "\n".join(r[0] for r in cur.fetchall())
        conn.close()
        if not args.keep_db:
            drop_database(BENCH_DB)

    total_load = sum(timings.values())
    lines = [
        "# Scale benchmark",
        "",
        f"Measured {date.today().isoformat()} by "
        "`scripts/benchmark_scale.py` against a scratch database "
        f"(`{BENCH_DB}`) using the exact SQL in `sql/`. The default demo "
        "dataset and database are not touched.",
        "",
        "## Environment",
        "",
        f"- PostgreSQL: {pg_version}",
        f"- Host: {platform.system()} {platform.machine()}, "
        "developer laptop, Docker Compose `postgres:16` container",
        f"- Dataset: {args.sales:,} generated sales rows "
        f"(+{stats['duplicate_sales']:,} duplicate lines, "
        f"{stats['orphan_sales']:,} orphan-customer rows), "
        f"{args.customers:,} customers, {args.products:,} products, "
        "seed 7, synthetic",
        f"- CSV generation: {gen_s:.1f}s (not part of pipeline timing)",
        "",
        "## Pipeline load time by layer",
        "",
        "| Layer | Seconds |",
        "|---|---:|",
    ]
    for layer in ["init", "bronze", "silver", "gold", "observability"]:
        if layer in timings:
            lines.append(f"| {layer} | {timings[layer]:.2f} |")
    lines += [
        f"| **total** | **{total_load:.2f}** |",
        "",
        "## Row counts after load",
        "",
        "| Table | Rows |",
        "|---|---:|",
    ]
    for tbl, n in counts.items():
        lines.append(f"| {tbl} | {n:,} |")
    lines += [
        "",
        "## Query time before / after indexes",
        "",
        "Median of 3 `EXPLAIN ANALYZE` runs, milliseconds. Indexes added: "
        "`silver.crm_sales (customer_id, order_date)`, `(order_date)`, "
        "`(product_key)`. Gold is views over silver, so silver indexes "
        "serve gold queries too.",
        "",
        "| Query | Before (ms) | After (ms) |",
        "|---|---:|---:|",
    ]
    for name in QUERIES:
        lines.append(f"| {name} | {before[name]:.1f} | {after[name]:.1f} |")
    lines += [
        "",
        "Full-table aggregations (monthly revenue, country revenue) stay "
        "sequential-scan bound, as expected; the selective customer "
        "history lookup is where the composite index pays off:",
        "",
        "```",
        plan_text,
        "```",
        "",
        "## Partitioning decision",
        "",
        "Monthly range partitioning of the fact/sales table was evaluated "
        "and **not adopted at this scale**: gold is views over silver, "
        f"and at ~{counts['silver.crm_sales']:,} silver sales rows the "
        "indexed monthly aggregation already runs in "
        f"{after['monthly_revenue']:.0f} ms and selective lookups in "
        f"{after['customer_history_lookup']:.2f} ms. Partitioning would "
        "add DDL/maintenance complexity (partition creation, unique-key "
        "restrictions on the silver PK, backfill routing) for pruning "
        "gains that only matter when queries filter to a small date "
        "range over a much larger table. Revisit when silver sales "
        "exceeds ~50M rows, when retention/archival by month is "
        "required, or when month-filtered queries dominate and measure "
        "slow despite the `(order_date)` index. See "
        "`docs/adr/0003-partitioning-decision.md`.",
        "",
        "Reproduce: `python3 scripts/benchmark_scale.py` "
        "(needs the Docker warehouse running; ~1M rows by default).",
        "",
    ]
    out = ROOT / "docs" / "benchmarks.md"
    out.write_text("\n".join(lines), encoding="utf-8")
    print(f"wrote {out}")
    print(json.dumps({"timings": timings, "counts": counts,
                      "before_ms": before, "after_ms": after}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
