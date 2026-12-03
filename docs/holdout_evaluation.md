# Holdout defect evaluation

Measured 2026-12-03 by `scripts/holdout_evaluation.py`: a separately seeded dataset (seed 20261204, 2,000 customers / 200 products / 10,000 sales, synthetic) with defect types and value patterns the original 414-defect manifest never contained. Before-fix result (v2.0, seed 20261203): 479/537 = 89.2% recall, 0 false positives, five documented gaps. v2.1 closed those gaps; this run uses a fresh seed so the fix is measured on unseen data, not the data that exposed the gaps.

| Defect type | Injected | Detected | Note |
|---|---:|---:|---|
| duplicate_customers | 30 | 30 |  |
| null_customer_ids | 12 | 12 |  |
| invalid_customer_ids | 8 | 8 |  |
| duplicate_products | 10 | 10 |  |
| negative_product_costs | 6 | 6 |  |
| duplicate_sales | 60 | 60 |  |
| orphan_customer_sales | 45 | 45 |  |
| orphan_product_sales | 45 | 45 |  |
| invalid_order_dates | 35 | 35 |  |
| inconsistent_sales_amounts | 80 | 80 |  |
| null_sales_amounts | 40 | 40 |  |
| non_numeric_sales_amounts | 15 | 15 |  |
| invalid_quantity | 25 | 25 |  |
| future_order_dates | 20 | 20 |  |
| duplicate_locations | 18 | 18 |  |
| duplicate_demographics | 14 | 14 |  |
| future_birth_dates | 16 | 16 |  |
| ship_before_order | 22 | 22 |  |
| duplicate_email_customers | 10 | 10 |  |
| zero_price_sales | 12 | 12 |  |
| unknown_category_products | 8 | 8 |  |
| future_created_date_customers | 6 | 6 |  |
| **Total** | **537** | **537** | |

- **Recall: 537/537 = 100.0%** (before-fix v2.0: 479/537 = 89.2%)
- **False positives: 0** untouched clean rows quarantined or lost out of 9,796 clean sales + 2,000 clean customers, so **precision = 100.0%**

Reproduce: `python3 scripts/holdout_evaluation.py` (needs the Docker warehouse running; uses a scratch database and drops it).
