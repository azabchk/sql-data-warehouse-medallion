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

## Grain, freshness, and SLA (v2)

Freshness = how current the data is after a successful daily run.
SLA = the contract this project sets for itself (portfolio scope:
measured by `audit.data_freshness` and the quality gate, not an
external commitment).

| Table | Grain | Freshness | SLA |
|---|---|---|---|
| `bronze.*` (6 tables) | one row per source record as received | as of last file load | loaded every run; never rejects |
| `silver.crm_customers` | one row per customer | same run as bronze | unique `customer_id`; rejects quarantined with reason |
| `silver.crm_products` | one row per product version | same run | unique `product_key`; cost ≥ 0 |
| `silver.crm_sales` | one row per order line | watermark = newest loaded `order_date` | amount = quantity × price; no orphans; watermark lag 0 after full load |
| `silver.erp_*` | one row per customer/category | same run | deduped; standardized codes |
| `gold.dim_customers` | one row per customer | view over silver (always current) | row count = silver customers |
| `gold.dim_products` | one row per current product | view over silver | row count = silver current products |
| `gold.fact_sales` | one row per order line | view over silver | bronze − quarantine = gold rows; revenue reconciles to bronze |
| `gold.dim_customers_history` | one row per customer version | updated by SCD2 merge each run | exactly one `is_current` row per customer |
| `quarantine.rejected_rows` | one row per rejected source row | latest full refresh | every reject has reason + raw payload |
| `audit.load_runs` | one row per table load | append-only | every load recorded with status/duration |
| `audit.watermarks` | one row per incremental source | advances only on success | never past `current_date` |

## ERD (gold star schema)

```mermaid
erDiagram
    DIM_CUSTOMERS ||--o{ FACT_SALES : "customer_key"
    DIM_PRODUCTS ||--o{ FACT_SALES : "product_key"
    DIM_CUSTOMERS ||--o{ DIM_CUSTOMERS_HISTORY : "customer_id (SCD2)"
    DIM_CUSTOMERS {
        int customer_key PK
        int customer_id UK
        text first_name
        text last_name
        text email
        text marital_status
        text gender
        date birth_date
        text country
        date created_date
    }
    DIM_PRODUCTS {
        int product_key PK
        int product_id UK
        text product_number UK
        text product_name
        text category
        text subcategory
        numeric cost
        text product_line
        date start_date
    }
    FACT_SALES {
        text order_number
        int customer_key FK
        int product_key FK
        date order_date
        date ship_date
        date due_date
        numeric sales_amount
        int quantity
        numeric price
    }
    DIM_CUSTOMERS_HISTORY {
        bigint customer_history_key PK
        int customer_id
        text row_hash
        timestamptz effective_from
        timestamptz effective_to
        boolean is_current
    }
```

## Observability views

| View | Grain | Owner | Freshness |
|---|---|---|---|
| `audit.latest_loads` | one row per table (latest load) | platform | per pipeline run |
| `audit.pipeline_metrics` | one row per layer | platform | per pipeline run |
| `audit.data_freshness` | one row per source | platform | per pipeline run |

## Real-data mode (database `warehouse_real`, v2.1)

| Table/view | Grain | Owner | Freshness |
|---|---|---|---|
| `bronze.invoice_lines` | one row per source invoice line as received | loader | per download |
| `silver.invoice_lines` | one row per cleaned invoice line | transformer | per incremental batch |
| `gold.dim_customers` | one row per customer + Unknown/Guest (-1) | transformer | view over silver |
| `gold.dim_products` | one row per StockCode | transformer | view over silver |
| `gold.fact_invoice_lines` | one row per invoice line (sales + returns flagged) | transformer | view over silver |
| `gold.fact_sales` | one row per merchandise sale line | transformer | view over silver |
| `gold.fact_returns` | one row per cancellation line | transformer | view over silver |
| `quarantine.rejected_rows` | one row per rejected real line | transformer | per batch |
| `audit.load_runs` / `audit.watermarks` | one row per load / per source | transformer | per batch |

Demo tables: owner = platform, freshness = per pipeline run,
grain as listed above.

## Real-data counts, attribution, missing-customer handling

Actual row counts from the full UCI run (2026-12-03):
`bronze.invoice_lines` 1,067,371 · `silver.invoice_lines` 1,023,844 ·
`quarantine.rejected_rows` 43,527 · `gold.dim_customers` 5,876
(+ Unknown/Guest member −1) · `gold.dim_products` 4,972 ·
`gold.fact_sales` 1,005,929 · `gold.fact_returns` 17,915.
Freshness: source is a static 2009–2011 extract; SLA is the row
accounting invariant bronze = silver + quarantine, asserted by the
runner. Grain: one row per invoice line in bronze/silver/facts.

Attribution: Chen, D. (2012). *Online Retail II* [Dataset]. UCI
Machine Learning Repository. https://doi.org/10.24432/C5CG6D —
licensed CC BY 4.0; raw data downloaded by script, never committed.

Missing-customer handling: 229,600 silver lines (22.4%) have no
Customer ID. They are **kept**, mapped to the Unknown/Guest dimension
member (key −1), preserving £2,568,806.36 net revenue and FK
integrity; customer-level analysis covers identified customers only
(ADR 0005). They are not quarantined and not silently dropped.
