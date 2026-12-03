# Data Quality Rules

The synthetic source data is dirty on purpose. Each defect and the silver
rule that fixes it:

| # | Source defect | Silver rule |
|---|---|---|
| 1 | Duplicate customers / products / locations / demographics | Keep latest record per business key (`ROW_NUMBER`) |
| 2 | Exact duplicate sales order lines | Dedupe on (`order_number`, `product_key`) |
| 3 | Null customer ids | Quarantined with reason (`null_customer_id`) |
| 4 | Inconsistent casing and whitespace in names | `initcap(btrim(...))` |
| 5 | Mixed gender / marital / product-line codes (`M`, `Male`, `m`, empty) | Mapped to `Male`/`Female`/`Unknown`, `Single`/`Married`/`Unknown`, `Road`/`Mountain`/`Touring`/`Other` |
| 6 | Country codes mixed with full names (`DE`, `USA`, `Egypt`) | Expanded to full country names |
| 7 | Invalid dates (`20231345`) | Parsed safely to `NULL` |
| 8 | Future birth dates | Set to `NULL` |
| 9 | Negative product cost | Set to 0 |
| 10 | Missing / inconsistent `sales_amount` | Recomputed as `quantity × price` |
| 11 | Orphan sales (missing customer or product) | Quarantined with reason (`orphan_customer` / `orphan_product`) |
| 12 | Stale product `end_date` | Recomputed with `LEAD(start_date) - 1 day` |

Verification: 25 SQL quality checks in `sql/quality/quality_checks.sql`
plus pytest integration tests in `tests/test_warehouse.py`.
