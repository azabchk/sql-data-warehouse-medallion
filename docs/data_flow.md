# Data Flow

## Bronze — raw ingestion
CSV files from two source systems (CRM and ERP) are loaded as-is into
all-TEXT tables with psql `\copy`. Nothing is rejected or transformed, so
every source defect stays auditable. Full refresh on every run.

## Silver — cleaning and standardization
`silver.load_silver()` (a stored procedure) rebuilds every silver table
from bronze:

- **Types**: ids cast to `INTEGER`, money to `NUMERIC(12,2)`, `YYYYMMDD`
  strings parsed to `DATE` via `silver.parse_yyyymmdd()`; invalid dates
  become `NULL` instead of failing the load.
- **Deduplication**: `ROW_NUMBER()` keeps the latest record per business
  key; exact duplicate order lines collapse to one.
- **Standardization**: names trimmed and title-cased, emails lower-cased,
  gender/marital/product-line codes expanded (`M` → `Male`, `R` → `Road`),
  country codes expanded (`DE` → `Germany`).
- **Business rules**: negative product cost becomes 0; product `end_date`
  is recomputed as the day before the next version starts; future birth
  dates become `NULL`; `sales_amount` is recomputed as
  `quantity × price` whenever it is null, non-positive, or inconsistent.
- **Referential integrity**: sales rows referencing a missing customer or
  product (orphans) are quarantined with a reason, never silently dropped.
- Rows with a null business key and duplicate rows are quarantined too;
  every load writes an `audit.load_runs` row.

## Gold — star schema
Views integrate the cleaned sources for analytics:

- `gold.dim_customers` joins CRM customers with ERP locations and
  demographics (CRM gender wins, ERP is the fallback) and adds a
  surrogate `customer_key`.
- `gold.dim_products` joins current CRM products with ERP categories and
  adds a surrogate `product_key`.
- `gold.fact_sales` joins silver sales to both dimensions through the
  surrogate keys, exposing `sales_amount`, `quantity`, and `price` as
  measures.

## Quality gate
`sql/quality/quality_checks.sql` returns one PASS/FAIL row per check
(duplicates, null keys, standardized values, orphan references, quarantine
accounting, bronze→gold row and revenue reconciliation, audit presence).
`scripts/defect_report.py` additionally proves injected defects (counted
in `datasets/defect_manifest.json`) equal detected defects. `scripts/run_quality_checks.py`
runs it and exits non-zero on any failure; CI runs the same gate plus
pytest integration tests.
