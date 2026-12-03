-- Load raw CSV files into bronze with psql \copy (client-side, so the same
-- script works inside Docker Compose and in CI). Run psql from the repo root.
-- Full refresh: truncate first so re-runs are idempotent.
TRUNCATE bronze.crm_customers, bronze.crm_products, bronze.crm_sales,
         bronze.erp_customer_locations, bronze.erp_customer_demographics,
         bronze.erp_product_categories;

\copy bronze.crm_customers FROM 'datasets/source_crm/customers.csv' WITH (FORMAT csv, HEADER true)
\copy bronze.crm_products FROM 'datasets/source_crm/products.csv' WITH (FORMAT csv, HEADER true)
\copy bronze.crm_sales FROM 'datasets/source_crm/sales.csv' WITH (FORMAT csv, HEADER true)
\copy bronze.erp_customer_locations FROM 'datasets/source_erp/customer_locations.csv' WITH (FORMAT csv, HEADER true)
\copy bronze.erp_customer_demographics FROM 'datasets/source_erp/customer_demographics.csv' WITH (FORMAT csv, HEADER true)
\copy bronze.erp_product_categories FROM 'datasets/source_erp/product_categories.csv' WITH (FORMAT csv, HEADER true)

-- Audit: bronze never rejects, so rows_read = rows_loaded, rejected = 0.
INSERT INTO audit.load_runs
    (batch_id, layer, table_name, rows_read, rows_loaded, rows_rejected,
     started_at, finished_at, duration_ms, status)
SELECT gen_random_uuid(), 'bronze', t.table_name, t.n, t.n, 0,
       clock_timestamp(), clock_timestamp(), 0, 'success'
FROM (
    SELECT 'bronze.crm_customers' AS table_name, count(*) AS n FROM bronze.crm_customers
    UNION ALL SELECT 'bronze.crm_products', count(*) FROM bronze.crm_products
    UNION ALL SELECT 'bronze.crm_sales', count(*) FROM bronze.crm_sales
    UNION ALL SELECT 'bronze.erp_customer_locations', count(*) FROM bronze.erp_customer_locations
    UNION ALL SELECT 'bronze.erp_customer_demographics', count(*) FROM bronze.erp_customer_demographics
    UNION ALL SELECT 'bronze.erp_product_categories', count(*) FROM bronze.erp_product_categories
) t;
