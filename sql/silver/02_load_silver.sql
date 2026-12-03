-- Silver load procedure: bronze (raw text) -> silver (clean, typed).
-- Full refresh. Every cleaning rule is documented inline; see also
-- docs/data_quality_rules.md.

-- Safe YYYYMMDD parser: invalid dates (e.g. 20231345) become NULL
-- instead of failing the load.
CREATE OR REPLACE FUNCTION silver.parse_yyyymmdd(p_value TEXT)
RETURNS DATE
LANGUAGE plpgsql
IMMUTABLE
AS $$
BEGIN
    IF p_value IS NULL OR btrim(p_value) !~ '^[0-9]{8}$' THEN
        RETURN NULL;
    END IF;
    RETURN to_date(btrim(p_value), 'YYYYMMDD');
EXCEPTION WHEN OTHERS THEN
    RETURN NULL;
END;
$$;

CREATE OR REPLACE PROCEDURE silver.load_silver()
LANGUAGE plpgsql
AS $$
DECLARE
    v_batch   UUID := gen_random_uuid();
    v_start   TIMESTAMPTZ;
    v_read    BIGINT;
    v_loaded  BIGINT;
    v_rejected BIGINT;
BEGIN
    TRUNCATE silver.crm_customers, silver.crm_products, silver.crm_sales,
             silver.erp_customer_locations, silver.erp_customer_demographics,
             silver.erp_product_categories;
    -- Quarantine reflects the latest full refresh; audit history accumulates.
    TRUNCATE quarantine.rejected_rows;

    -- ===== Customers =====
    v_start := clock_timestamp();
    SELECT count(*) INTO v_read FROM bronze.crm_customers;
    INSERT INTO quarantine.rejected_rows (source_table, business_key, reason, payload)
    SELECT 'bronze.crm_customers', NULL, 'null_customer_id', to_jsonb(c)
    FROM bronze.crm_customers c
    WHERE NULLIF(btrim(c.customer_id), '') IS NULL;
    INSERT INTO quarantine.rejected_rows (source_table, business_key, reason, payload)
    SELECT 'bronze.crm_customers', customer_id, 'duplicate_customer_id', payload
    FROM (SELECT c.customer_id, to_jsonb(c) AS payload,
                 ROW_NUMBER() OVER (PARTITION BY NULLIF(btrim(c.customer_id), '')
                     ORDER BY silver.parse_yyyymmdd(c.created_date) DESC NULLS LAST) AS rn
          FROM bronze.crm_customers c
          WHERE NULLIF(btrim(c.customer_id), '') IS NOT NULL) d
    WHERE rn > 1;
    INSERT INTO silver.crm_customers
    SELECT customer_id, first_name, last_name, email, gender, marital_status, created_date
    FROM (
        SELECT NULLIF(btrim(customer_id), '')::INTEGER AS customer_id,
            initcap(btrim(first_name)) AS first_name,
            initcap(btrim(last_name)) AS last_name,
            lower(btrim(email)) AS email,
            CASE upper(btrim(coalesce(gender, '')))
                WHEN 'M' THEN 'Male' WHEN 'MALE' THEN 'Male'
                WHEN 'F' THEN 'Female' WHEN 'FEMALE' THEN 'Female'
                ELSE 'Unknown' END AS gender,
            CASE upper(btrim(coalesce(marital_status, '')))
                WHEN 'S' THEN 'Single' WHEN 'SINGLE' THEN 'Single'
                WHEN 'M' THEN 'Married' WHEN 'MARRIED' THEN 'Married'
                ELSE 'Unknown' END AS marital_status,
            silver.parse_yyyymmdd(created_date) AS created_date,
            ROW_NUMBER() OVER (PARTITION BY NULLIF(btrim(customer_id), '')
                ORDER BY silver.parse_yyyymmdd(created_date) DESC NULLS LAST) AS rn
        FROM bronze.crm_customers
        WHERE NULLIF(btrim(customer_id), '') IS NOT NULL
    ) deduped WHERE rn = 1;
    GET DIAGNOSTICS v_loaded = ROW_COUNT;
    SELECT count(*) INTO v_rejected FROM quarantine.rejected_rows
     WHERE source_table = 'bronze.crm_customers';
    INSERT INTO audit.load_runs (batch_id, layer, table_name, rows_read, rows_loaded,
        rows_rejected, started_at, finished_at, duration_ms, status)
    VALUES (v_batch, 'silver', 'silver.crm_customers', v_read, v_loaded, v_rejected,
        v_start, clock_timestamp(),
        (extract(epoch FROM clock_timestamp() - v_start) * 1000)::BIGINT, 'success');

    -- ===== Products =====
    v_start := clock_timestamp();
    SELECT count(*) INTO v_read FROM bronze.crm_products;
    INSERT INTO quarantine.rejected_rows (source_table, business_key, reason, payload)
    SELECT 'bronze.crm_products', product_id, 'duplicate_product_id', payload
    FROM (SELECT p.product_id, to_jsonb(p) AS payload,
                 ROW_NUMBER() OVER (PARTITION BY NULLIF(btrim(p.product_id), '')
                     ORDER BY silver.parse_yyyymmdd(p.start_date) DESC NULLS LAST) AS rn
          FROM bronze.crm_products p
          WHERE NULLIF(btrim(p.product_id), '') IS NOT NULL) d
    WHERE rn > 1;
    INSERT INTO silver.crm_products
    SELECT product_id, product_key, product_name, category_id, cost, product_line,
           start_date,
           (LEAD(start_date) OVER (PARTITION BY product_key ORDER BY start_date)
            - INTERVAL '1 day')::DATE
    FROM (
        SELECT NULLIF(btrim(product_id), '')::INTEGER AS product_id,
            btrim(product_key) AS product_key,
            initcap(btrim(product_name)) AS product_name,
            btrim(category_id) AS category_id,
            CASE WHEN NULLIF(btrim(cost), '')::NUMERIC < 0 THEN 0
                 ELSE coalesce(NULLIF(btrim(cost), '')::NUMERIC, 0) END AS cost,
            CASE upper(btrim(coalesce(product_line, '')))
                WHEN 'R' THEN 'Road' WHEN 'ROAD' THEN 'Road'
                WHEN 'M' THEN 'Mountain' WHEN 'MOUNTAIN' THEN 'Mountain'
                WHEN 'T' THEN 'Touring' WHEN 'TOURING' THEN 'Touring'
                ELSE 'Other' END AS product_line,
            silver.parse_yyyymmdd(start_date) AS start_date,
            ROW_NUMBER() OVER (PARTITION BY NULLIF(btrim(product_id), '')
                ORDER BY silver.parse_yyyymmdd(start_date) DESC NULLS LAST) AS rn
        FROM bronze.crm_products
        WHERE NULLIF(btrim(product_id), '') IS NOT NULL
    ) deduped WHERE rn = 1;
    GET DIAGNOSTICS v_loaded = ROW_COUNT;
    SELECT count(*) INTO v_rejected FROM quarantine.rejected_rows
     WHERE source_table = 'bronze.crm_products';
    INSERT INTO audit.load_runs (batch_id, layer, table_name, rows_read, rows_loaded,
        rows_rejected, started_at, finished_at, duration_ms, status)
    VALUES (v_batch, 'silver', 'silver.crm_products', v_read, v_loaded, v_rejected,
        v_start, clock_timestamp(),
        (extract(epoch FROM clock_timestamp() - v_start) * 1000)::BIGINT, 'success');

    -- ===== Sales (orphans quarantined with reason, never silently dropped) =====
    v_start := clock_timestamp();
    SELECT count(*) INTO v_read FROM bronze.crm_sales;
    INSERT INTO quarantine.rejected_rows (source_table, business_key, reason, payload)
    SELECT 'bronze.crm_sales', order_number, 'duplicate_order_line', payload
    FROM (SELECT s.order_number, to_jsonb(s) AS payload,
                 ROW_NUMBER() OVER (PARTITION BY btrim(s.order_number), btrim(s.product_key)
                     ORDER BY s.customer_id) AS rn
          FROM bronze.crm_sales s) d
    WHERE rn > 1;
    INSERT INTO quarantine.rejected_rows (source_table, business_key, reason, payload)
    SELECT 'bronze.crm_sales', s.order_number, 'orphan_customer', to_jsonb(s)
    FROM bronze.crm_sales s
    WHERE NOT EXISTS (SELECT 1 FROM silver.crm_customers c
                      WHERE c.customer_id = NULLIF(btrim(s.customer_id), '')::INTEGER);
    INSERT INTO quarantine.rejected_rows (source_table, business_key, reason, payload)
    SELECT 'bronze.crm_sales', s.order_number, 'orphan_product', to_jsonb(s)
    FROM bronze.crm_sales s
    WHERE EXISTS (SELECT 1 FROM silver.crm_customers c
                  WHERE c.customer_id = NULLIF(btrim(s.customer_id), '')::INTEGER)
      AND NOT EXISTS (SELECT 1 FROM silver.crm_products p
                      WHERE p.product_key = btrim(s.product_key));
    INSERT INTO silver.crm_sales
    SELECT order_number, product_key, customer_id, order_date, ship_date,
           due_date, sales_amount, quantity, price
    FROM (
        SELECT btrim(s.order_number) AS order_number,
            btrim(s.product_key) AS product_key,
            NULLIF(btrim(s.customer_id), '')::INTEGER AS customer_id,
            silver.parse_yyyymmdd(s.order_date) AS order_date,
            silver.parse_yyyymmdd(s.ship_date) AS ship_date,
            silver.parse_yyyymmdd(s.due_date) AS due_date,
            CASE WHEN NULLIF(btrim(s.sales_amount), '')::NUMERIC IS NULL
                  OR NULLIF(btrim(s.sales_amount), '')::NUMERIC <= 0
                  OR NULLIF(btrim(s.sales_amount), '')::NUMERIC
                     <> coalesce(NULLIF(btrim(s.quantity), '')::INTEGER, 0)
                        * abs(coalesce(NULLIF(btrim(s.price), '')::NUMERIC, 0))
                THEN coalesce(NULLIF(btrim(s.quantity), '')::INTEGER, 0)
                     * abs(coalesce(NULLIF(btrim(s.price), '')::NUMERIC, 0))
                ELSE NULLIF(btrim(s.sales_amount), '')::NUMERIC END AS sales_amount,
            coalesce(NULLIF(btrim(s.quantity), '')::INTEGER, 0) AS quantity,
            abs(coalesce(NULLIF(btrim(s.price), '')::NUMERIC, 0)) AS price,
            ROW_NUMBER() OVER (PARTITION BY btrim(s.order_number), btrim(s.product_key)
                ORDER BY s.customer_id) AS rn
        FROM bronze.crm_sales s
        WHERE EXISTS (SELECT 1 FROM silver.crm_customers c
                      WHERE c.customer_id = NULLIF(btrim(s.customer_id), '')::INTEGER)
          AND EXISTS (SELECT 1 FROM silver.crm_products p
                      WHERE p.product_key = btrim(s.product_key))
    ) deduped WHERE rn = 1;
    GET DIAGNOSTICS v_loaded = ROW_COUNT;
    SELECT count(*) INTO v_rejected FROM quarantine.rejected_rows
     WHERE source_table = 'bronze.crm_sales';
    INSERT INTO audit.load_runs (batch_id, layer, table_name, rows_read, rows_loaded,
        rows_rejected, started_at, finished_at, duration_ms, status)
    VALUES (v_batch, 'silver', 'silver.crm_sales', v_read, v_loaded, v_rejected,
        v_start, clock_timestamp(),
        (extract(epoch FROM clock_timestamp() - v_start) * 1000)::BIGINT, 'success');
    -- Seed the incremental watermark at the newest loaded order date.
    INSERT INTO audit.watermarks (source_table, watermark_value)
    SELECT 'bronze.crm_sales', max(order_date) FROM silver.crm_sales
    ON CONFLICT (source_table) DO UPDATE
        SET watermark_value = EXCLUDED.watermark_value, updated_at = now();

    -- ===== ERP locations =====
    v_start := clock_timestamp();
    SELECT count(*) INTO v_read FROM bronze.erp_customer_locations;
    INSERT INTO quarantine.rejected_rows (source_table, business_key, reason, payload)
    SELECT 'bronze.erp_customer_locations', customer_id, 'duplicate_customer_id', payload
    FROM (SELECT l.customer_id, to_jsonb(l) AS payload,
                 ROW_NUMBER() OVER (PARTITION BY NULLIF(btrim(l.customer_id), '')
                     ORDER BY l.country) AS rn
          FROM bronze.erp_customer_locations l
          WHERE NULLIF(btrim(l.customer_id), '') IS NOT NULL) d
    WHERE rn > 1;
    INSERT INTO silver.erp_customer_locations
    SELECT customer_id, country
    FROM (
        SELECT NULLIF(btrim(customer_id), '')::INTEGER AS customer_id,
            CASE upper(btrim(coalesce(country, '')))
                WHEN 'DE' THEN 'Germany' WHEN 'GERMANY' THEN 'Germany'
                WHEN 'US' THEN 'United States' WHEN 'USA' THEN 'United States'
                WHEN 'UNITED STATES' THEN 'United States'
                WHEN 'EG' THEN 'Egypt' WHEN 'EGYPT' THEN 'Egypt'
                WHEN 'UZ' THEN 'Uzbekistan' WHEN 'UZBEKISTAN' THEN 'Uzbekistan'
                WHEN 'FR' THEN 'France' WHEN 'FRANCE' THEN 'France'
                WHEN 'UK' THEN 'United Kingdom' WHEN 'UNITED KINGDOM' THEN 'United Kingdom'
                WHEN '' THEN 'Unknown'
                ELSE initcap(btrim(country)) END AS country,
            ROW_NUMBER() OVER (PARTITION BY NULLIF(btrim(customer_id), '')
                ORDER BY country) AS rn
        FROM bronze.erp_customer_locations
        WHERE NULLIF(btrim(customer_id), '') IS NOT NULL
    ) deduped WHERE rn = 1;
    GET DIAGNOSTICS v_loaded = ROW_COUNT;
    SELECT count(*) INTO v_rejected FROM quarantine.rejected_rows
     WHERE source_table = 'bronze.erp_customer_locations';
    INSERT INTO audit.load_runs (batch_id, layer, table_name, rows_read, rows_loaded,
        rows_rejected, started_at, finished_at, duration_ms, status)
    VALUES (v_batch, 'silver', 'silver.erp_customer_locations', v_read, v_loaded,
        v_rejected, v_start, clock_timestamp(),
        (extract(epoch FROM clock_timestamp() - v_start) * 1000)::BIGINT, 'success');

    -- ===== ERP demographics =====
    v_start := clock_timestamp();
    SELECT count(*) INTO v_read FROM bronze.erp_customer_demographics;
    INSERT INTO quarantine.rejected_rows (source_table, business_key, reason, payload)
    SELECT 'bronze.erp_customer_demographics', customer_id, 'duplicate_customer_id', payload
    FROM (SELECT d.customer_id, to_jsonb(d) AS payload,
                 ROW_NUMBER() OVER (PARTITION BY NULLIF(btrim(d.customer_id), '')
                     ORDER BY d.birth_date) AS rn
          FROM bronze.erp_customer_demographics d
          WHERE NULLIF(btrim(d.customer_id), '') IS NOT NULL) x
    WHERE rn > 1;
    INSERT INTO silver.erp_customer_demographics
    SELECT customer_id,
           CASE WHEN birth_date > CURRENT_DATE THEN NULL ELSE birth_date END, gender
    FROM (
        SELECT NULLIF(btrim(customer_id), '')::INTEGER AS customer_id,
            silver.parse_yyyymmdd(birth_date) AS birth_date,
            CASE upper(btrim(coalesce(gender, '')))
                WHEN 'M' THEN 'Male' WHEN 'MALE' THEN 'Male'
                WHEN 'F' THEN 'Female' WHEN 'FEMALE' THEN 'Female'
                ELSE 'Unknown' END AS gender,
            ROW_NUMBER() OVER (PARTITION BY NULLIF(btrim(customer_id), '')
                ORDER BY birth_date) AS rn
        FROM bronze.erp_customer_demographics
        WHERE NULLIF(btrim(customer_id), '') IS NOT NULL
    ) deduped WHERE rn = 1;
    GET DIAGNOSTICS v_loaded = ROW_COUNT;
    SELECT count(*) INTO v_rejected FROM quarantine.rejected_rows
     WHERE source_table = 'bronze.erp_customer_demographics';
    INSERT INTO audit.load_runs (batch_id, layer, table_name, rows_read, rows_loaded,
        rows_rejected, started_at, finished_at, duration_ms, status)
    VALUES (v_batch, 'silver', 'silver.erp_customer_demographics', v_read, v_loaded,
        v_rejected, v_start, clock_timestamp(),
        (extract(epoch FROM clock_timestamp() - v_start) * 1000)::BIGINT, 'success');

    -- ===== ERP product categories =====
    v_start := clock_timestamp();
    SELECT count(*) INTO v_read FROM bronze.erp_product_categories;
    INSERT INTO silver.erp_product_categories
    SELECT btrim(category_id), initcap(btrim(category)),
           initcap(btrim(subcategory)), initcap(btrim(maintenance_required))
    FROM bronze.erp_product_categories
    WHERE NULLIF(btrim(category_id), '') IS NOT NULL
    ON CONFLICT (category_id) DO NOTHING;
    GET DIAGNOSTICS v_loaded = ROW_COUNT;
    INSERT INTO audit.load_runs (batch_id, layer, table_name, rows_read, rows_loaded,
        rows_rejected, started_at, finished_at, duration_ms, status)
    VALUES (v_batch, 'silver', 'silver.erp_product_categories', v_read, v_loaded, 0,
        v_start, clock_timestamp(),
        (extract(epoch FROM clock_timestamp() - v_start) * 1000)::BIGINT, 'success');
END;
$$;

-- Incremental sales load: only bronze rows newer than the watermark are
-- processed; the watermark then advances. Safe to re-run: a second call
-- with no new bronze rows loads zero rows (idempotent).
CREATE OR REPLACE PROCEDURE silver.load_sales_incremental()
LANGUAGE plpgsql
AS $$
DECLARE
    v_start TIMESTAMPTZ := clock_timestamp();
    v_watermark DATE;
    v_read BIGINT;
    v_loaded BIGINT;
    v_rejected BIGINT := 0;
    v_new_watermark DATE;
BEGIN
    SELECT watermark_value INTO v_watermark FROM audit.watermarks
     WHERE source_table = 'bronze.crm_sales';
    v_watermark := coalesce(v_watermark, DATE '1900-01-01');

    SELECT count(*), max(silver.parse_yyyymmdd(order_date))
      INTO v_read, v_new_watermark
      FROM bronze.crm_sales
     WHERE silver.parse_yyyymmdd(order_date) > v_watermark;

    INSERT INTO quarantine.rejected_rows (source_table, business_key, reason, payload)
    SELECT 'bronze.crm_sales', s.order_number,
           CASE WHEN NOT EXISTS (SELECT 1 FROM silver.crm_customers c
                   WHERE c.customer_id = NULLIF(btrim(s.customer_id), '')::INTEGER)
                THEN 'orphan_customer' ELSE 'orphan_product' END,
           to_jsonb(s)
    FROM bronze.crm_sales s
    WHERE silver.parse_yyyymmdd(s.order_date) > v_watermark
      AND (NOT EXISTS (SELECT 1 FROM silver.crm_customers c
              WHERE c.customer_id = NULLIF(btrim(s.customer_id), '')::INTEGER)
        OR NOT EXISTS (SELECT 1 FROM silver.crm_products p
              WHERE p.product_key = btrim(s.product_key)));
    GET DIAGNOSTICS v_rejected = ROW_COUNT;

    INSERT INTO silver.crm_sales
    SELECT btrim(s.order_number), btrim(s.product_key),
           NULLIF(btrim(s.customer_id), '')::INTEGER,
           silver.parse_yyyymmdd(s.order_date),
           silver.parse_yyyymmdd(s.ship_date),
           silver.parse_yyyymmdd(s.due_date),
           CASE WHEN NULLIF(btrim(s.sales_amount), '')::NUMERIC IS NULL
                  OR NULLIF(btrim(s.sales_amount), '')::NUMERIC <= 0
                  OR NULLIF(btrim(s.sales_amount), '')::NUMERIC
                     <> coalesce(NULLIF(btrim(s.quantity), '')::INTEGER, 0)
                        * abs(coalesce(NULLIF(btrim(s.price), '')::NUMERIC, 0))
                THEN coalesce(NULLIF(btrim(s.quantity), '')::INTEGER, 0)
                     * abs(coalesce(NULLIF(btrim(s.price), '')::NUMERIC, 0))
                ELSE NULLIF(btrim(s.sales_amount), '')::NUMERIC END,
           coalesce(NULLIF(btrim(s.quantity), '')::INTEGER, 0),
           abs(coalesce(NULLIF(btrim(s.price), '')::NUMERIC, 0))
    FROM bronze.crm_sales s
    WHERE silver.parse_yyyymmdd(s.order_date) > v_watermark
      AND EXISTS (SELECT 1 FROM silver.crm_customers c
                  WHERE c.customer_id = NULLIF(btrim(s.customer_id), '')::INTEGER)
      AND EXISTS (SELECT 1 FROM silver.crm_products p
                  WHERE p.product_key = btrim(s.product_key))
    ON CONFLICT (order_number, product_key) DO NOTHING;
    GET DIAGNOSTICS v_loaded = ROW_COUNT;

    IF v_new_watermark IS NOT NULL THEN
        INSERT INTO audit.watermarks (source_table, watermark_value)
        VALUES ('bronze.crm_sales', v_new_watermark)
        ON CONFLICT (source_table) DO UPDATE
            SET watermark_value = EXCLUDED.watermark_value, updated_at = now();
    END IF;

    INSERT INTO audit.load_runs (batch_id, layer, table_name, rows_read, rows_loaded,
        rows_rejected, started_at, finished_at, duration_ms, status)
    VALUES (gen_random_uuid(), 'silver-incremental', 'silver.crm_sales',
        coalesce(v_read, 0), v_loaded, v_rejected, v_start, clock_timestamp(),
        (extract(epoch FROM clock_timestamp() - v_start) * 1000)::BIGINT, 'success');
END;
$$;

CALL silver.load_silver();
