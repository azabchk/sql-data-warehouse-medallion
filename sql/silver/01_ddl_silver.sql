-- Silver layer: cleaned, typed, deduplicated, standardized data.
-- One table per source entity; integration happens in gold.
DROP TABLE IF EXISTS silver.crm_customers CASCADE;
CREATE TABLE silver.crm_customers (
    customer_id    INTEGER PRIMARY KEY,
    first_name     TEXT,
    last_name      TEXT,
    email          TEXT,
    gender         TEXT,
    marital_status TEXT,
    created_date   DATE,
    dwh_create_date TIMESTAMPTZ NOT NULL DEFAULT now()
);

DROP TABLE IF EXISTS silver.crm_products CASCADE;
CREATE TABLE silver.crm_products (
    product_id   INTEGER PRIMARY KEY,
    product_key  TEXT NOT NULL UNIQUE,
    product_name TEXT,
    category_id  TEXT,
    cost         NUMERIC(12, 2),
    product_line TEXT,
    start_date   DATE,
    end_date     DATE,
    dwh_create_date TIMESTAMPTZ NOT NULL DEFAULT now()
);

DROP TABLE IF EXISTS silver.crm_sales CASCADE;
CREATE TABLE silver.crm_sales (
    order_number TEXT NOT NULL,
    product_key  TEXT NOT NULL,
    customer_id  INTEGER NOT NULL,
    order_date   DATE,
    ship_date    DATE,
    due_date     DATE,
    sales_amount NUMERIC(12, 2) NOT NULL,
    quantity     INTEGER NOT NULL,
    price        NUMERIC(12, 2) NOT NULL,
    dwh_create_date TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (order_number, product_key)
);

DROP TABLE IF EXISTS silver.erp_customer_locations CASCADE;
CREATE TABLE silver.erp_customer_locations (
    customer_id INTEGER PRIMARY KEY,
    country     TEXT,
    dwh_create_date TIMESTAMPTZ NOT NULL DEFAULT now()
);

DROP TABLE IF EXISTS silver.erp_customer_demographics CASCADE;
CREATE TABLE silver.erp_customer_demographics (
    customer_id INTEGER PRIMARY KEY,
    birth_date  DATE,
    gender      TEXT,
    dwh_create_date TIMESTAMPTZ NOT NULL DEFAULT now()
);

DROP TABLE IF EXISTS silver.erp_product_categories CASCADE;
CREATE TABLE silver.erp_product_categories (
    category_id          TEXT PRIMARY KEY,
    category             TEXT,
    subcategory          TEXT,
    maintenance_required TEXT,
    dwh_create_date TIMESTAMPTZ NOT NULL DEFAULT now()
);
