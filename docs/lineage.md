# Column-level lineage (gold)

Every gold column traced to its source column(s) and transformation.
Bronze is raw TEXT as received; typing/cleaning happens in silver
(`silver.load_silver()`), integration in gold views.

## gold.dim_customers

| Gold column | Source | Transformation |
|---|---|---|
| `customer_key` | — | `row_number()` surrogate over `customer_id` |
| `customer_id` | `bronze.crm_customers.customer_id` | safe integer parse; null/invalid ids quarantined; deduped by latest `created_date` |
| `first_name`, `last_name` | `bronze.crm_customers` | trimmed, `initcap` |
| `email` | `bronze.crm_customers.email` | trimmed, lowercased |
| `marital_status` | `bronze.crm_customers.marital_status` | S/Single→Single, M/Married→Married, else Unknown |
| `gender` | CRM `gender`, fallback ERP demographics `gender` | M/Male→Male, F/Female→Female, else Unknown; CRM wins unless Unknown |
| `birth_date` | `bronze.erp_customer_demographics.birth_date` | YYYYMMDD parse; future dates nulled |
| `country` | `bronze.erp_customer_locations.country` | codes expanded (DE→Germany, US/USA→United States, …), missing→Unknown |
| `created_date` | `bronze.crm_customers.created_date` | YYYYMMDD parse, invalid→NULL |

## gold.dim_products

| Gold column | Source | Transformation |
|---|---|---|
| `product_key` | — | `row_number()` surrogate over `product_id` |
| `product_id` | `bronze.crm_products.product_id` | safe integer parse; invalid ids quarantined; deduped |
| `product_number` | `bronze.crm_products.product_key` | trimmed business key |
| `product_name` | `bronze.crm_products.product_name` | trimmed, `initcap` |
| `category`, `subcategory`, `maintenance_required` | `bronze.erp_product_categories` via `category_id` | left join; title-cased in silver |
| `cost` | `bronze.crm_products.cost` | numeric parse; negative/null→0 |
| `product_line` | `bronze.crm_products.product_line` | R→Road, M→Mountain, T→Touring, else Other |
| `start_date` | `bronze.crm_products.start_date` | YYYYMMDD parse; only current version (`end_date IS NULL`) exposed |

## gold.fact_sales

| Gold column | Source | Transformation |
|---|---|---|
| `order_number` | `bronze.crm_sales.order_number` | trimmed; deduped on (`order_number`, `product_key`) |
| `customer_key` | `gold.dim_customers` | join on `customer_id`; orphan sales quarantined, never reach gold |
| `product_key` | `gold.dim_products` | join on `product_number` = sales `product_key`; orphans quarantined |
| `order_date`, `ship_date`, `due_date` | `bronze.crm_sales` | YYYYMMDD parse, invalid→NULL; future order dates quarantined |
| `sales_amount` | `bronze.crm_sales.sales_amount` | recomputed as `quantity × abs(price)` when null, ≤0, non-numeric, or inconsistent |
| `quantity` | `bronze.crm_sales.quantity` | integer parse; ≤0/non-numeric quarantined (`invalid_quantity`) |
| `price` | `bronze.crm_sales.price` | numeric parse, `abs()` |

## gold.dim_customers_history (SCD Type 2)

Same attributes as `gold.dim_customers`, versioned: `row_hash` is
`md5()` over the tracked attributes; a hash change closes the current
row (`effective_to`, `is_current = false`) and inserts a new version.
See `gold.load_dim_customers_scd2()`.
