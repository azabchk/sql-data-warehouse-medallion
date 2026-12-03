# Data Catalog

## Bronze (raw, all TEXT)

| Table | Source file | Grain |
|---|---|---|
| `bronze.crm_customers` | `datasets/source_crm/customers.csv` | one row per customer record as received (duplicates included) |
| `bronze.crm_products` | `datasets/source_crm/products.csv` | one row per product record as received |
| `bronze.crm_sales` | `datasets/source_crm/sales.csv` | one row per order line as received |
| `bronze.erp_customer_locations` | `datasets/source_erp/customer_locations.csv` | one row per customer location record |
| `bronze.erp_customer_demographics` | `datasets/source_erp/customer_demographics.csv` | one row per customer demographics record |
| `bronze.erp_product_categories` | `datasets/source_erp/product_categories.csv` | one row per product category |

## Silver (cleaned, typed)

| Table | Primary key | Notes |
|---|---|---|
| `silver.crm_customers` | `customer_id` | deduplicated, standardized gender/marital status |
| `silver.crm_products` | `product_id` | `product_key` unique; `end_date` recomputed; NULL end_date = current |
| `silver.crm_sales` | (`order_number`, `product_key`) | amount = quantity × price; orphans removed |
| `silver.erp_customer_locations` | `customer_id` | country codes expanded to full names |
| `silver.erp_customer_demographics` | `customer_id` | future birth dates nulled |
| `silver.erp_product_categories` | `category_id` | labels title-cased |

## Gold (star schema views)

| View | Grain | Key columns |
|---|---|---|
| `gold.dim_customers` | one row per customer | `customer_key` (surrogate), `customer_id` (business) |
| `gold.dim_products` | one row per current product | `product_key` (surrogate), `product_number` (business) |
| `gold.fact_sales` | one row per order line | `order_number`, `customer_key`, `product_key`, measures: `sales_amount`, `quantity`, `price` |

## Quarantine & audit

| Table | Grain | Notes |
|---|---|---|
| `quarantine.rejected_rows` | one row per rejected source row | `source_table`, `business_key`, `reason`, raw `payload` (JSONB) |
| `audit.load_runs` | one row per table load | rows read/loaded/rejected, duration, status, batch id |
| `audit.watermarks` | one row per incremental source | high-water mark for `silver.load_sales_incremental()` |
| `gold.dim_customers_history` | one row per customer version | SCD Type 2: `effective_from/to`, `is_current`, `row_hash` |
