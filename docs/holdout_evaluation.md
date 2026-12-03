# Holdout defect evaluation

Measured 2026-12-03 by `scripts/holdout_evaluation.py`: a separately seeded dataset (seed 20261203, 2,000 customers / 200 products / 10,000 sales, synthetic) with defect types and value patterns the original 414-defect manifest never contained. Unlike the v1 report, this is a blind test: some types are known gaps and are counted as missed.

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
| ship_before_order | 22 | 0 | missed (22 reached silver/gold): no ship_date >= order_date rule yet |
| duplicate_email_customers | 10 | 0 | missed (10 reached silver/gold): email uniqueness is not enforced |
| zero_price_sales | 12 | 0 | missed (12 reached silver/gold): price = 0 passes amount = quantity * price |
| unknown_category_products | 8 | 0 | missed (8 reached silver/gold): category FK to ERP is not enforced |
| future_created_date_customers | 6 | 0 | missed (6 reached silver/gold): created_date sanity is not checked |
| **Total** | **537** | **479** | |

- **Recall: 479/537 = 89.2%** (misses are the five known gaps above; every other injected type was fully detected)
- **False positives: 0** untouched clean rows quarantined or lost out of 9,796 clean sales + 2,000 clean customers, so **precision = 100.0%**

Reproduce: `python3 scripts/holdout_evaluation.py` (needs the Docker warehouse running; uses a scratch database and drops it).
