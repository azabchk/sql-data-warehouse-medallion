-- Gold layer: business-ready star schema.
-- Dimensions integrate CRM + ERP; the fact table joins sales to both
-- dimensions through surrogate keys. Views keep gold always in sync
-- with silver after a reload.
DROP VIEW IF EXISTS gold.fact_sales CASCADE;
DROP VIEW IF EXISTS gold.dim_customers CASCADE;
DROP VIEW IF EXISTS gold.dim_products CASCADE;

CREATE VIEW gold.dim_customers AS
SELECT
    row_number() OVER (ORDER BY c.customer_id) AS customer_key,
    c.customer_id,
    c.first_name,
    c.last_name,
    c.email,
    c.marital_status,
    -- CRM gender wins; fall back to ERP when CRM does not know.
    CASE WHEN c.gender <> 'Unknown' THEN c.gender
         ELSE coalesce(d.gender, 'Unknown') END AS gender,
    d.birth_date,
    coalesce(l.country, 'Unknown') AS country,
    c.created_date
FROM silver.crm_customers c
LEFT JOIN silver.erp_customer_locations l
       ON l.customer_id = c.customer_id
LEFT JOIN silver.erp_customer_demographics d
       ON d.customer_id = c.customer_id;

CREATE VIEW gold.dim_products AS
SELECT
    row_number() OVER (ORDER BY p.product_id) AS product_key,
    p.product_id,
    p.product_key AS product_number,
    p.product_name,
    cat.category,
    cat.subcategory,
    cat.maintenance_required,
    p.cost,
    p.product_line,
    p.start_date
FROM silver.crm_products p
LEFT JOIN silver.erp_product_categories cat
       ON cat.category_id = p.category_id
WHERE p.end_date IS NULL;  -- current version only

CREATE VIEW gold.fact_sales AS
SELECT
    s.order_number,
    dc.customer_key,
    dp.product_key,
    s.order_date,
    s.ship_date,
    s.due_date,
    s.sales_amount,
    s.quantity,
    s.price
FROM silver.crm_sales s
JOIN gold.dim_customers dc ON dc.customer_id = s.customer_id
JOIN gold.dim_products dp ON dp.product_number = s.product_key;

-- SCD Type 2 history for customers: every attribute change closes the
-- current version (effective_to set, is_current = false) and inserts a new
-- one. gold.dim_customers above stays the current-state view the fact
-- table joins; this table is the auditable history. The pipeline bootstrap
-- recreates it from the current snapshot; gold.load_dim_customers_scd2()
-- is the incremental merge used after that.
DROP TABLE IF EXISTS gold.dim_customers_history;
CREATE TABLE gold.dim_customers_history (
    customer_history_key BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    customer_id    INTEGER NOT NULL,
    first_name     TEXT,
    last_name      TEXT,
    email          TEXT,
    marital_status TEXT,
    gender         TEXT,
    birth_date     DATE,
    country        TEXT,
    row_hash       TEXT NOT NULL,
    effective_from TIMESTAMPTZ NOT NULL DEFAULT now(),
    effective_to   TIMESTAMPTZ,
    is_current     BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE OR REPLACE PROCEDURE gold.load_dim_customers_scd2()
LANGUAGE plpgsql
AS $$
BEGIN
    -- Close versions whose tracked attributes changed or that disappeared.
    UPDATE gold.dim_customers_history h
       SET effective_to = clock_timestamp(), is_current = false
     WHERE h.is_current
       AND NOT EXISTS (
           SELECT 1 FROM gold.dim_customers d
            WHERE d.customer_id = h.customer_id
              AND md5(concat_ws('|', d.first_name, d.last_name, d.email,
                        d.marital_status, d.gender,
                        coalesce(d.birth_date::TEXT, ''), d.country)) = h.row_hash);
    -- Insert new customers and new versions of changed customers.
    -- clock_timestamp() (not now()) so versions created inside one
    -- transaction still get strictly ordered effective timestamps.
    INSERT INTO gold.dim_customers_history
        (customer_id, first_name, last_name, email, marital_status, gender,
         birth_date, country, row_hash, effective_from)
    SELECT d.customer_id, d.first_name, d.last_name, d.email, d.marital_status,
           d.gender, d.birth_date, d.country,
           md5(concat_ws('|', d.first_name, d.last_name, d.email,
               d.marital_status, d.gender,
               coalesce(d.birth_date::TEXT, ''), d.country)),
           clock_timestamp()
      FROM gold.dim_customers d
     WHERE NOT EXISTS (
           SELECT 1 FROM gold.dim_customers_history h
            WHERE h.customer_id = d.customer_id AND h.is_current);
END;
$$;

CALL gold.load_dim_customers_scd2();

-- Audit the gold build.
INSERT INTO audit.load_runs
    (batch_id, layer, table_name, rows_read, rows_loaded, rows_rejected,
     started_at, finished_at, duration_ms, status)
SELECT gen_random_uuid(), 'gold', t.table_name, t.n, t.n, 0,
       clock_timestamp(), clock_timestamp(), 0, 'success'
FROM (
    SELECT 'gold.dim_customers' AS table_name, count(*) AS n FROM gold.dim_customers
    UNION ALL SELECT 'gold.dim_products', count(*) FROM gold.dim_products
    UNION ALL SELECT 'gold.fact_sales', count(*) FROM gold.fact_sales
    UNION ALL SELECT 'gold.dim_customers_history', count(*) FROM gold.dim_customers_history
) t;
