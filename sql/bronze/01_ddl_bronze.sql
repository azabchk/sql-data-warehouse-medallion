-- Bronze layer: raw source data, loaded as-is.
-- All columns are TEXT on purpose: bronze never rejects or transforms data,
-- so every source issue stays visible and auditable. Types are enforced
-- in the silver layer.
DROP TABLE IF EXISTS bronze.crm_customers CASCADE;
CREATE TABLE bronze.crm_customers (
    customer_id    TEXT,
    first_name     TEXT,
    last_name      TEXT,
    email          TEXT,
    gender         TEXT,
    marital_status TEXT,
    created_date   TEXT
);

DROP TABLE IF EXISTS bronze.crm_products CASCADE;
CREATE TABLE bronze.crm_products (
    product_id   TEXT,
    product_key  TEXT,
    product_name TEXT,
    category_id  TEXT,
    cost         TEXT,
    product_line TEXT,
    start_date   TEXT,
    end_date     TEXT
);

DROP TABLE IF EXISTS bronze.crm_sales CASCADE;
CREATE TABLE bronze.crm_sales (
    order_number TEXT,
    product_key  TEXT,
    customer_id  TEXT,
    order_date   TEXT,
    ship_date    TEXT,
    due_date     TEXT,
    sales_amount TEXT,
    quantity     TEXT,
    price        TEXT
);

DROP TABLE IF EXISTS bronze.erp_customer_locations CASCADE;
CREATE TABLE bronze.erp_customer_locations (
    customer_id TEXT,
    country     TEXT
);

DROP TABLE IF EXISTS bronze.erp_customer_demographics CASCADE;
CREATE TABLE bronze.erp_customer_demographics (
    customer_id TEXT,
    birth_date  TEXT,
    gender      TEXT
);

DROP TABLE IF EXISTS bronze.erp_product_categories CASCADE;
CREATE TABLE bronze.erp_product_categories (
    category_id          TEXT,
    category             TEXT,
    subcategory          TEXT,
    maintenance_required TEXT
);
