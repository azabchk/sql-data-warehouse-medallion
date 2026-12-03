-- Backfill: reprocess bronze sales for a date range into silver.
--
-- Use cases: a late-arriving file landed in bronze with order dates at or
-- below the incremental watermark (so load_sales_incremental() will never
-- pick it up), or a cleaning rule changed and a period must be rebuilt.
--
-- Idempotent: rows in the range are deleted and rebuilt from bronze with
-- the same dedupe / orphan / quantity / future-date rules as the full
-- load, so calling it twice with the same range yields identical silver
-- contents. Quarantine is intentionally not rewritten by a backfill (it
-- reflects the last full refresh); rejected rows inside the range are
-- counted in the audit row instead.
CREATE OR REPLACE PROCEDURE silver.backfill_sales(p_start DATE, p_end DATE)
LANGUAGE plpgsql
AS $$
DECLARE
    v_start    TIMESTAMPTZ := clock_timestamp();
    v_read     BIGINT;
    v_loaded   BIGINT;
    v_rejected BIGINT;
BEGIN
    IF p_start IS NULL OR p_end IS NULL OR p_start > p_end THEN
        RAISE EXCEPTION 'backfill_sales: invalid range % .. %', p_start, p_end;
    END IF;

    SELECT count(*) INTO v_read
    FROM bronze.crm_sales s
    WHERE silver.parse_yyyymmdd(s.order_date) BETWEEN p_start AND p_end;

    DELETE FROM silver.crm_sales
    WHERE order_date BETWEEN p_start AND p_end;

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
            row_number() OVER (PARTITION BY btrim(s.order_number),
                btrim(s.product_key) ORDER BY s.customer_id) AS rn
        FROM bronze.crm_sales s
        WHERE silver.parse_yyyymmdd(s.order_date) BETWEEN p_start AND p_end
    ) deduped
    WHERE rn = 1 AND customer_ok AND product_ok AND quantity > 0
      AND order_date <= current_date;
    GET DIAGNOSTICS v_loaded = ROW_COUNT;
    v_rejected := v_read - v_loaded;

    INSERT INTO audit.load_runs (batch_id, layer, table_name, rows_read,
        rows_loaded, rows_rejected, started_at, finished_at, duration_ms,
        status)
    VALUES (gen_random_uuid(), 'silver-backfill', 'silver.crm_sales',
        v_read, v_loaded, v_rejected, v_start, clock_timestamp(),
        (extract(epoch FROM clock_timestamp() - v_start) * 1000)::BIGINT,
        'success');
END;
$$;
