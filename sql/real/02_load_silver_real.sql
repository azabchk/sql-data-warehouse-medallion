-- Silver load for real invoice lines, by invoice-date range so the
-- runner can demonstrate incremental loading (year 1, then year 2 by
-- watermark). Rules, in priority order (one reason per rejected row):
--   missing_key / invalid_typed_value / duplicate_exact_row (includes
--   the overlap between the two Excel sheets) /
--   non_product_stock_code (postage, fees, adjustments, test, vouchers)
--   / negative_price / negative_quantity_non_cancellation /
--   zero_quantity.
-- Kept, not quarantined: cancellations (flagged returns), missing
-- customer_id (Unknown/Guest member key -1 in gold), zero price
-- (flagged), missing description.
CREATE OR REPLACE PROCEDURE silver.load_invoice_lines(p_from TIMESTAMP, p_to TIMESTAMP)
LANGUAGE plpgsql
AS $$
DECLARE
    v_batch    UUID := gen_random_uuid();
    v_start    TIMESTAMPTZ := clock_timestamp();
    v_read     BIGINT;
    v_loaded   BIGINT;
    v_rejected BIGINT;
BEGIN
    CREATE TEMP TABLE classified ON COMMIT DROP AS
    WITH typed AS (
        SELECT b.*,
            CASE WHEN b.quantity ~ '^-?[0-9]+$' THEN b.quantity::INTEGER END AS qty,
            CASE WHEN b.price ~ '^-?[0-9]+(\.[0-9]+)?$' THEN b.price::NUMERIC END AS prc,
            CASE WHEN b.invoice_date ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2}$'
                 THEN b.invoice_date::TIMESTAMP END AS inv_ts,
            CASE WHEN b.customer_id ~ '^[0-9]+$' THEN b.customer_id::INTEGER END AS cust_id,
            row_number() OVER (
                PARTITION BY b.invoice, b.stock_code, b.description, b.quantity,
                             b.invoice_date, b.price, b.customer_id, b.country
                ORDER BY b.source_sheet, b.row_number) AS dup_rn
        FROM bronze.invoice_lines b
        WHERE b.invoice_date >= to_char(p_from, 'YYYY-MM-DD HH24:MI:SS')
          AND b.invoice_date < to_char(p_to, 'YYYY-MM-DD HH24:MI:SS')
    )
    SELECT *,
        CASE
            WHEN coalesce(invoice, '') = '' OR coalesce(stock_code, '') = ''
                THEN 'missing_key'
            WHEN qty IS NULL OR prc IS NULL OR inv_ts IS NULL
                THEN 'invalid_typed_value'
            WHEN dup_rn > 1 THEN 'duplicate_exact_row'
            WHEN stock_code IN ('POST', 'DOT', 'M', 'm', 'C2', 'C3', 'D', 'S',
                                'BANK CHARGES', 'ADJUST', 'ADJUST2', 'AMAZONFEE',
                                'CRUK', 'B', 'TEST001', 'TEST002', 'GIFT')
                 OR stock_code LIKE 'gift\_%'
                THEN 'non_product_stock_code'
            WHEN prc < 0 THEN 'negative_price'
            WHEN qty < 0 AND invoice NOT LIKE 'C%'
                THEN 'negative_quantity_non_cancellation'
            WHEN qty = 0 THEN 'zero_quantity'
        END AS reject_reason
    FROM typed;

    SELECT count(*) INTO v_read FROM classified;

    INSERT INTO quarantine.rejected_rows (source_table, business_key, reason, payload)
    SELECT 'bronze.invoice_lines', invoice || '/' || stock_code, reject_reason,
           to_jsonb(c) - 'reject_reason' - 'qty' - 'prc' - 'inv_ts' - 'cust_id' - 'dup_rn'
    FROM classified c
    WHERE reject_reason IS NOT NULL;
    GET DIAGNOSTICS v_rejected = ROW_COUNT;

    INSERT INTO silver.invoice_lines
    SELECT invoice, stock_code, NULLIF(description, ''), qty, inv_ts, prc,
           cust_id, NULLIF(country, ''),
           invoice LIKE 'C%', prc = 0, qty * prc, source_sheet, row_number
    FROM classified
    WHERE reject_reason IS NULL;
    GET DIAGNOSTICS v_loaded = ROW_COUNT;

    INSERT INTO audit.watermarks (source_table, watermark_value)
    VALUES ('bronze.invoice_lines', p_to)
    ON CONFLICT (source_table) DO UPDATE
        SET watermark_value = EXCLUDED.watermark_value, updated_at = now();

    INSERT INTO audit.load_runs
        (batch_id, layer, table_name, rows_read, rows_loaded, rows_rejected,
         started_at, finished_at, duration_ms, status)
    VALUES (v_batch, 'silver', 'silver.invoice_lines', v_read, v_loaded,
            v_rejected, v_start, clock_timestamp(),
            (extract(epoch FROM clock_timestamp() - v_start) * 1000)::BIGINT,
            'success');
END;
$$;
