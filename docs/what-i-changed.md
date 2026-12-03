# What I changed vs the tutorial approach

Inspired by Data with Baraa's
["SQL Data Warehouse from Scratch"](https://youtu.be/9GVqKuTVANE), which
builds a medallion warehouse (CRM + ERP → bronze/silver/gold star schema)
in SQL Server. This repository is an original implementation — own dataset,
own SQL — and deliberately goes beyond the tutorial in these ways:

| Area | Tutorial approach | This project |
|---|---|---|
| Database | SQL Server | PostgreSQL 16 in Docker Compose (see ADR 0001) |
| Data | Provided course CSVs | Seeded synthetic generator (`scripts/generate_source_data.py`) with a counted defect manifest |
| Defects | Cleaned inline, results eyeballed | 414 defects injected and counted; `scripts/defect_report.py` proves injected = detected, exits non-zero on mismatch |
| Rejected rows | Filtered out in `WHERE` clauses | Quarantine table (`quarantine.rejected_rows`) with reason + raw JSON payload per row — nothing silently dropped |
| Load visibility | Print statements | `audit.load_runs`: rows read/loaded/rejected, duration, status per table load |
| Loading | Full refresh only | Full refresh **plus** watermark-based incremental sales load (`silver.load_sales_incremental()`), idempotency-tested |
| Verification | Manual quality queries | 20 automated PASS/FAIL checks incl. bronze→gold row and revenue reconciliation; runner exit code gates CI |
| Dimension history | Current-state dimensions | SCD Type 2 customer history (`gold.dim_customers_history`) with hash-based change detection |
| Tests / CI | None | 41 pytest tests (12 at first publish, grown since); GitHub Actions re-runs pipeline + quality gate + defect report + tests on every push |
| Decisions | — | ADRs in `docs/adr/` |

What I kept from the tutorial's approach because it is sound: medallion
layering, all-TEXT bronze, `ROW_NUMBER` deduplication keeping the latest
record, code standardization in silver, surrogate keys and star schema in
gold, and documenting naming conventions, data flow, and the data catalog.
