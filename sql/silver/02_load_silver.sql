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

-- Safe numeric parsers (v2): a non-numeric value such as 'ABC' in an id or
-- amount column becomes NULL (and the row is quarantined or corrected by
-- the rules below) instead of aborting the whole load with a cast error.
-- SQL-language (not plpgsql) so the planner can inline these in bulk
-- loads; the digit cap keeps the cast overflow-safe.
CREATE OR REPLACE FUNCTION silver.parse_integer(p_value TEXT)
RETURNS INTEGER
LANGUAGE sql
IMMUTABLE
AS $$
    SELECT CASE WHEN btrim(p_value) ~ '^-?[0-9]{1,9}$'
                THEN btrim(p_value)::INTEGER END
$$;

CREATE OR REPLACE FUNCTION silver.parse_numeric(p_value TEXT)
RETURNS NUMERIC
LANGUAGE sql
IMMUTABLE
AS $$
    SELECT CASE WHEN btrim(p_value) ~ '^-?[0-9]+(\.[0-9]+)?$'
                THEN btrim(p_value)::NUMERIC END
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
    SELECT 'bronze.crm_customers', c.customer_id, 'invalid_customer_id', to_jsonb(c)
    FROM bronze.crm_customers c
    WHERE NULLIF(btrim(c.customer_id), '') IS NOT NULL
      AND silver.parse_integer(c.customer_id) IS NULL;
    INSERT INTO quarantine.rejected_rows (source_table, business_key, reason, payload)
    SELECT 'bronze.crm_customers', customer_id, 'duplicate_customer_id', payload
    FROM (SELECT c.customer_id, to_jsonb(c) AS payload,
                 row_number() OVER (PARTITION BY silver.parse_integer(c.customer_id)
                     ORDER BY silver.parse_yyyymmdd(c.created_date) DESC NULLS LAST) AS rn
          FROM bronze.crm_customers c
          WHERE silver.parse_integer(c.customer_id) IS NOT NULL) d
    WHERE rn > 1;
    -- v2.1: close holdout gaps. Precedence after duplicate id:
    -- future_created_date, then duplicate_email (keep lowest customer_id).
    INSERT INTO quarantine.rejected_rows (source_table, business_key, reason, payload)
    SELECT 'bronze.crm_customers', customer_id, 'future_created_date', payload
    FROM (SELECT c.customer_id, to_jsonb(c) AS payload,
                 silver.parse_yyyymmdd(c.created_date) AS created_dt,
                 row_number() OVER (PARTITION BY silver.parse_integer(c.customer_id)
                     ORDER BY silver.parse_yyyymmdd(c.created_date) DESC NULLS LAST) AS rn
          FROM bronze.crm_customers c
          WHERE silver.parse_integer(c.customer_id) IS NOT NULL) d
    WHERE rn = 1 AND created_dt > current_date;
    INSERT INTO quarantine.rejected_rows (source_table, business_key, reason, payload)
    SELECT 'bronze.crm_customers', customer_id, 'duplicate_email', payload
    FROM (SELECT c.customer_id, to_jsonb(c) AS payload,
                 row_number() OVER (PARTITION BY silver.parse_integer(c.customer_id)
                     ORDER BY silver.parse_yyyymmdd(c.created_date) DESC NULLS LAST) AS rn,
                 row_number() OVER (PARTITION BY lower(btrim(c.email))
                     ORDER BY silver.parse_integer(c.customer_id),
                              silver.parse_yyyymmdd(c.created_date) DESC NULLS LAST) AS email_rn
          FROM bronze.crm_customers c
          WHERE silver.parse_integer(c.customer_id) IS NOT NULL
            AND coalesce(silver.parse_yyyymmdd(c.created_date), DATE '1900-01-01')
                <= current_date
            AND NULLIF(btrim(c.email), '') IS NOT NULL) d
    WHERE rn = 1 AND email_rn > 1;
    INSERT INTO silver.crm_customers
    SELECT customer_id, first_name, last_name, email, gender, marital_status, created_date
    FROM (
        SELECT silver.parse_integer(customer_id) AS customer_id,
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
            row_number() OVER (PARTITION BY silver.parse_integer(customer_id)
                ORDER BY silver.parse_yyyymmdd(created_date) DESC NULLS LAST) AS rn,
            row_number() OVER (PARTITION BY lower(btrim(email))
                ORDER BY silver.parse_integer(customer_id),
                         silver.parse_yyyymmdd(created_date) DESC NULLS LAST) AS email_rn
        FROM bronze.crm_customers
        WHERE silver.parse_integer(customer_id) IS NOT NULL
    ) deduped WHERE rn = 1
      AND coalesce(created_date, DATE '1900-01-01') <= current_date
      AND (coalesce(email, '') = '' OR email_rn = 1);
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
    SELECT 'bronze.crm_products', p.product_id, 'invalid_product_id', to_jsonb(p)
    FROM bronze.crm_products p
    WHERE NULLIF(btrim(p.product_id), '') IS NOT NULL
      AND silver.parse_integer(p.product_id) IS NULL;
    INSERT INTO quarantine.rejected_rows (source_table, business_key, reason, payload)
    SELECT 'bronze.crm_products', product_id, 'duplicate_product_id', payload
    FROM (SELECT p.product_id, to_jsonb(p) AS payload,
                 row_number() OVER (PARTITION BY silver.parse_integer(p.product_id)
                     ORDER BY silver.parse_yyyymmdd(p.start_date) DESC NULLS LAST) AS rn
          FROM bronze.crm_products p
          WHERE silver.parse_integer(p.product_id) IS NOT NULL) d
    WHERE rn > 1;
    INSERT INTO quarantine.rejected_rows (source_table, business_key, reason, payload)
    SELECT 'bronze.crm_products', product_id, 'unknown_category', payload
    FROM (SELECT p.product_id, to_jsonb(p) AS payload, btrim(p.category_id) AS cat_id,
                 row_number() OVER (PARTITION BY silver.parse_integer(p.product_id)
                     ORDER BY silver.parse_yyyymmdd(p.start_date) DESC NULLS LAST) AS rn
          FROM bronze.crm_products p
          WHERE silver.parse_integer(p.product_id) IS NOT NULL) d
    WHERE rn = 1 AND NOT EXISTS (
        SELECT 1 FROM bronze.erp_product_categories c
        WHERE btrim(c.category_id) = d.cat_id);
    INSERT INTO silver.crm_products
    SELECT product_id, product_key, product_name, category_id, cost, product_line,
           start_date,
           (lead(start_date) OVER (PARTITION BY product_key ORDER BY start_date)
            - INTERVAL '1 day')::DATE
    FROM (
        SELECT silver.parse_integer(product_id) AS product_id,
            btrim(product_key) AS product_key,
            initcap(btrim(product_name)) AS product_name,
            btrim(category_id) AS category_id,
            CASE WHEN silver.parse_numeric(cost) < 0 THEN 0
                 ELSE coalesce(silver.parse_numeric(cost), 0) END AS cost,
            CASE upper(btrim(coalesce(product_line, '')))
                WHEN 'R' THEN 'Road' WHEN 'ROAD' THEN 'Road'
                WHEN 'M' THEN 'Mountain' WHEN 'MOUNTAIN' THEN 'Mountain'
                WHEN 'T' THEN 'Touring' WHEN 'TOURING' THEN 'Touring'
                ELSE 'Other' END AS product_line,
            silver.parse_yyyymmdd(start_date) AS start_date,
            row_number() OVER (PARTITION BY silver.parse_integer(product_id)
                ORDER BY silver.parse_yyyymmdd(start_date) DESC NULLS LAST) AS rn
        FROM bronze.crm_products
        WHERE silver.parse_integer(product_id) IS NOT NULL
    ) deduped WHERE rn = 1 AND EXISTS (
        SELECT 1 FROM bronze.erp_product_categories c
        WHERE btrim(c.category_id) = deduped.category_id);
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
                 row_number() OVER (PARTITION BY btrim(s.order_number), btrim(s.product_key)
                     ORDER BY s.customer_id) AS rn
          FROM bronze.crm_sales s) d
    WHERE rn > 1;
    -- Reject precedence (each refused row is quarantined exactly once, so
    -- bronze - quarantine = gold keeps holding): duplicate_order_line,
    -- then orphan_customer, orphan_product, invalid_quantity,
    -- future_order_date. Orphan/quantity/date checks run on the deduped
    -- (rn = 1) rows only.
    INSERT INTO quarantine.rejected_rows (source_table, business_key, reason, payload)
    SELECT 'bronze.crm_sales', d.order_number, d.reason, d.payload
    FROM (SELECT s.order_number, to_jsonb(s) AS payload,
                 CASE
                     WHEN NOT EXISTS (SELECT 1 FROM silver.crm_customers c
                             WHERE c.customer_id = silver.parse_integer(s.customer_id))
                         THEN 'orphan_customer'
                     WHEN NOT EXISTS (SELECT 1 FROM silver.crm_products p
                             WHERE p.product_key = btrim(s.product_key))
                         THEN 'orphan_product'
                     WHEN coalesce(silver.parse_integer(s.quantity), 0) <= 0
                         THEN 'invalid_quantity'
                     WHEN silver.parse_yyyymmdd(s.order_date) > current_date
                         THEN 'future_order_date'
                     WHEN silver.parse_yyyymmdd(s.ship_date)
                          < silver.parse_yyyymmdd(s.order_date)
                         THEN 'ship_before_order'
                     WHEN coalesce(silver.parse_numeric(s.price), 0) = 0
                         THEN 'zero_price'
                 END AS reason,
                 row_number() OVER (PARTITION BY btrim(s.order_number),
                     btrim(s.product_key) ORDER BY s.customer_id) AS rn
          FROM bronze.crm_sales s) d
    WHERE d.rn = 1 AND d.reason IS NOT NULL;
    INSERT INTO silver.crm_sales
    SELECT order_number, product_key, customer_id, order_date, ship_date,
           due_date, sales_amount, quantity, price
    FROM (
        SELECT btrim(s.order_number) AS order_number,
            btrim(s.product_key) AS product_key,
            silver.parse_integer(s.customer_id) AS customer_id,
            silver.parse_yyyymmdd(s.order_date) AS order_date,
            silver.parse_yyyymmdd(s.ship_date) AS ship_date,
            silver.parse_yyyymmdd(s.due_date) AS due_date,
            CASE WHEN silver.parse_numeric(s.sales_amount) IS NULL
                  OR silver.parse_numeric(s.sales_amount) <= 0
                  OR silver.parse_numeric(s.sales_amount)
                     <> coalesce(silver.parse_integer(s.quantity), 0)
                        * abs(coalesce(silver.parse_numeric(s.price), 0))
                THEN coalesce(silver.parse_integer(s.quantity), 0)
                     * abs(coalesce(silver.parse_numeric(s.price), 0))
                ELSE silver.parse_numeric(s.sales_amount) END AS sales_amount,
            coalesce(silver.parse_integer(s.quantity), 0) AS quantity,
            abs(coalesce(silver.parse_numeric(s.price), 0)) AS price,
            EXISTS (SELECT 1 FROM silver.crm_customers c
                    WHERE c.customer_id = silver.parse_integer(s.customer_id))
                AS customer_ok,
            EXISTS (SELECT 1 FROM silver.crm_products p
                    WHERE p.product_key = btrim(s.product_key)) AS product_ok,
            row_number() OVER (PARTITION BY btrim(s.order_number), btrim(s.product_key)
                ORDER BY s.customer_id) AS rn
        FROM bronze.crm_sales s
    ) deduped
    WHERE rn = 1 AND customer_ok AND product_ok AND quantity > 0
      AND coalesce(order_date, DATE '1900-01-01') <= current_date
      AND (ship_date IS NULL OR order_date IS NULL OR ship_date >= order_date)
      AND price > 0;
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
    SELECT 'bronze.erp_customer_locations', l.customer_id, 'invalid_customer_id', to_jsonb(l)
    FROM bronze.erp_customer_locations l
    WHERE NULLIF(btrim(l.customer_id), '') IS NOT NULL
      AND silver.parse_integer(l.customer_id) IS NULL;
    INSERT INTO quarantine.rejected_rows (source_table, business_key, reason, payload)
    SELECT 'bronze.erp_customer_locations', customer_id, 'duplicate_customer_id', payload
    FROM (SELECT l.customer_id, to_jsonb(l) AS payload,
                 row_number() OVER (PARTITION BY silver.parse_integer(l.customer_id)
                     ORDER BY l.country) AS rn
          FROM bronze.erp_customer_locations l
          WHERE silver.parse_integer(l.customer_id) IS NOT NULL) d
    WHERE rn > 1;
    INSERT INTO silver.erp_customer_locations
    SELECT customer_id, country
    FROM (
        SELECT silver.parse_integer(customer_id) AS customer_id,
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
            row_number() OVER (PARTITION BY silver.parse_integer(customer_id)
                ORDER BY country) AS rn
        FROM bronze.erp_customer_locations
        WHERE silver.parse_integer(customer_id) IS NOT NULL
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
    SELECT 'bronze.erp_customer_demographics', d.customer_id, 'invalid_customer_id', to_jsonb(d)
    FROM bronze.erp_customer_demographics d
    WHERE NULLIF(btrim(d.customer_id), '') IS NOT NULL
      AND silver.parse_integer(d.customer_id) IS NULL;
    INSERT INTO quarantine.rejected_rows (source_table, business_key, reason, payload)
    SELECT 'bronze.erp_customer_demographics', customer_id, 'duplicate_customer_id', payload
    FROM (SELECT d.customer_id, to_jsonb(d) AS payload,
                 row_number() OVER (PARTITION BY silver.parse_integer(d.customer_id)
                     ORDER BY d.birth_date) AS rn
          FROM bronze.erp_customer_demographics d
          WHERE silver.parse_integer(d.customer_id) IS NOT NULL) x
    WHERE rn > 1;
    INSERT INTO silver.erp_customer_demographics
    SELECT customer_id,
           CASE WHEN birth_date > current_date THEN NULL ELSE birth_date END, gender
    FROM (
        SELECT silver.parse_integer(customer_id) AS customer_id,
            silver.parse_yyyymmdd(birth_date) AS birth_date,
            CASE upper(btrim(coalesce(gender, '')))
                WHEN 'M' THEN 'Male' WHEN 'MALE' THEN 'Male'
                WHEN 'F' THEN 'Female' WHEN 'FEMALE' THEN 'Female'
                ELSE 'Unknown' END AS gender,
            row_number() OVER (PARTITION BY silver.parse_integer(customer_id)
                ORDER BY birth_date) AS rn
        FROM bronze.erp_customer_demographics
        WHERE silver.parse_integer(customer_id) IS NOT NULL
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

    -- The watermark never advances past current_date: a future-dated row
    -- is quarantined, and letting it move the watermark would silently
    -- skip every legitimate row dated between today and that future date.
    SELECT count(*),
           max(silver.parse_yyyymmdd(order_date))
               FILTER (WHERE silver.parse_yyyymmdd(order_date) <= current_date)
      INTO v_read, v_new_watermark
      FROM bronze.crm_sales
     WHERE silver.parse_yyyymmdd(order_date) > v_watermark;

    INSERT INTO quarantine.rejected_rows (source_table, business_key, reason, payload)
    SELECT 'bronze.crm_sales', s.order_number,
           CASE WHEN NOT EXISTS (SELECT 1 FROM silver.crm_customers c
                   WHERE c.customer_id = silver.parse_integer(s.customer_id))
                THEN 'orphan_customer'
                WHEN NOT EXISTS (SELECT 1 FROM silver.crm_products p
                   WHERE p.product_key = btrim(s.product_key))
                THEN 'orphan_product'
                WHEN coalesce(silver.parse_integer(s.quantity), 0) <= 0
                THEN 'invalid_quantity'
                ELSE 'future_order_date' END,
           to_jsonb(s)
    FROM bronze.crm_sales s
    WHERE silver.parse_yyyymmdd(s.order_date) > v_watermark
      AND (NOT EXISTS (SELECT 1 FROM silver.crm_customers c
              WHERE c.customer_id = silver.parse_integer(s.customer_id))
        OR NOT EXISTS (SELECT 1 FROM silver.crm_products p
              WHERE p.product_key = btrim(s.product_key))
        OR coalesce(silver.parse_integer(s.quantity), 0) <= 0
        OR silver.parse_yyyymmdd(s.order_date) > current_date);
    GET DIAGNOSTICS v_rejected = ROW_COUNT;

    INSERT INTO silver.crm_sales
    SELECT btrim(s.order_number), btrim(s.product_key),
           silver.parse_integer(s.customer_id),
           silver.parse_yyyymmdd(s.order_date),
           silver.parse_yyyymmdd(s.ship_date),
           silver.parse_yyyymmdd(s.due_date),
           CASE WHEN silver.parse_numeric(s.sales_amount) IS NULL
                  OR silver.parse_numeric(s.sales_amount) <= 0
                  OR silver.parse_numeric(s.sales_amount)
                     <> coalesce(silver.parse_integer(s.quantity), 0)
                        * abs(coalesce(silver.parse_numeric(s.price), 0))
                THEN coalesce(silver.parse_integer(s.quantity), 0)
                     * abs(coalesce(silver.parse_numeric(s.price), 0))
                ELSE silver.parse_numeric(s.sales_amount) END,
           coalesce(silver.parse_integer(s.quantity), 0),
           abs(coalesce(silver.parse_numeric(s.price), 0))
    FROM bronze.crm_sales s
    WHERE silver.parse_yyyymmdd(s.order_date) > v_watermark
      AND EXISTS (SELECT 1 FROM silver.crm_customers c
                  WHERE c.customer_id = silver.parse_integer(s.customer_id))
      AND EXISTS (SELECT 1 FROM silver.crm_products p
                  WHERE p.product_key = btrim(s.product_key))
      AND coalesce(silver.parse_integer(s.quantity), 0) > 0
      AND silver.parse_yyyymmdd(s.order_date) <= current_date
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
