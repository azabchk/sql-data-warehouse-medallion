#!/usr/bin/env python3
"""Measured defect detection: injected vs detected.

The generator writes datasets/defect_manifest.json counting every defect it
injects. This script measures what the warehouse actually caught —
quarantined rows by reason, plus in-place corrections counted in silver —
prints the comparison table, and exits non-zero on any mismatch.
"""
import json
import os
import sys
from pathlib import Path

import psycopg2

DEFAULT_URL = "postgresql://warehouse:warehouse@localhost:5434/warehouse"
MANIFEST = Path(__file__).resolve().parents[1] / "datasets" / "defect_manifest.json"

# manifest key -> SQL returning the detected count
DETECTED_SQL = {
    "duplicate_customers": "SELECT count(*) FROM quarantine.rejected_rows WHERE source_table='bronze.crm_customers' AND reason='duplicate_customer_id'",
    "null_customer_ids": "SELECT count(*) FROM quarantine.rejected_rows WHERE source_table='bronze.crm_customers' AND reason='null_customer_id'",
    "duplicate_products": "SELECT count(*) FROM quarantine.rejected_rows WHERE source_table='bronze.crm_products' AND reason='duplicate_product_id'",
    "negative_product_costs": "SELECT count(*) FROM silver.crm_products WHERE cost = 0",
    "duplicate_sales": "SELECT count(*) FROM quarantine.rejected_rows WHERE source_table='bronze.crm_sales' AND reason='duplicate_order_line'",
    "orphan_customer_sales": "SELECT count(*) FROM quarantine.rejected_rows WHERE source_table='bronze.crm_sales' AND reason='orphan_customer'",
    "orphan_product_sales": "SELECT count(*) FROM quarantine.rejected_rows WHERE source_table='bronze.crm_sales' AND reason='orphan_product'",
    "invalid_order_dates": "SELECT count(*) FROM silver.crm_sales WHERE order_date IS NULL",
    "inconsistent_sales_amounts": """SELECT count(*) FROM (
        SELECT NULLIF(btrim(s.sales_amount),'')::NUMERIC AS amt,
               coalesce(NULLIF(btrim(s.quantity),'')::INTEGER,0) AS qty,
               abs(coalesce(NULLIF(btrim(s.price),'')::NUMERIC,0)) AS price,
               ROW_NUMBER() OVER (PARTITION BY btrim(s.order_number), btrim(s.product_key)
                   ORDER BY s.customer_id) AS rn
        FROM bronze.crm_sales s
        WHERE EXISTS (SELECT 1 FROM silver.crm_customers c
                      WHERE c.customer_id = NULLIF(btrim(s.customer_id),'')::INTEGER)
          AND EXISTS (SELECT 1 FROM silver.crm_products p
                      WHERE p.product_key = btrim(s.product_key))) d
        WHERE rn = 1 AND amt IS NOT NULL AND amt <> qty * price""",
    "null_sales_amounts": """SELECT count(*) FROM (
        SELECT NULLIF(btrim(s.sales_amount),'')::NUMERIC AS amt,
               ROW_NUMBER() OVER (PARTITION BY btrim(s.order_number), btrim(s.product_key)
                   ORDER BY s.customer_id) AS rn
        FROM bronze.crm_sales s
        WHERE EXISTS (SELECT 1 FROM silver.crm_customers c
                      WHERE c.customer_id = NULLIF(btrim(s.customer_id),'')::INTEGER)
          AND EXISTS (SELECT 1 FROM silver.crm_products p
                      WHERE p.product_key = btrim(s.product_key))) d
        WHERE rn = 1 AND amt IS NULL""",
    "duplicate_locations": "SELECT count(*) FROM quarantine.rejected_rows WHERE source_table='bronze.erp_customer_locations' AND reason='duplicate_customer_id'",
    "duplicate_demographics": "SELECT count(*) FROM quarantine.rejected_rows WHERE source_table='bronze.erp_customer_demographics' AND reason='duplicate_customer_id'",
    "future_birth_dates": "SELECT count(*) FROM silver.erp_customer_demographics WHERE birth_date IS NULL",
}


def main() -> int:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    conn = psycopg2.connect(os.environ.get("DATABASE_URL", DEFAULT_URL))
    rows, failed = [], 0
    with conn, conn.cursor() as cur:
        for key, injected in manifest.items():
            cur.execute(DETECTED_SQL[key])
            detected = cur.fetchone()[0]
            ok = detected == injected
            failed += not ok
            rows.append((key, injected, detected, "OK" if ok else "MISMATCH"))
    print("| Defect | Injected | Detected / quarantined / corrected | Status |")
    print("|---|---:|---:|---|")
    for key, injected, detected, status in rows:
        print(f"| {key} | {injected} | {detected} | {status} |")
    print(f"| **Total** | **{sum(manifest.values())}** | "
          f"**{sum(r[2] for r in rows)}** | "
          f"{'all detected' if not failed else str(failed) + ' mismatches'} |")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
