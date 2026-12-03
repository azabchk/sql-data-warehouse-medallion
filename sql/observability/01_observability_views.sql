-- Observability views over the audit tables (v2).
-- scripts/observability_report.py renders these as a Markdown report;
-- CI uploads that report as a build artifact.

-- Latest recorded load per layer/table.
CREATE OR REPLACE VIEW audit.latest_loads AS
SELECT DISTINCT ON (layer, table_name)
    layer,
    table_name,
    rows_read,
    rows_loaded,
    rows_rejected,
    CASE WHEN rows_read > 0
         THEN round(100.0 * rows_rejected / rows_read, 2)
         ELSE 0 END AS reject_rate_pct,
    duration_ms,
    status,
    finished_at
FROM audit.load_runs
ORDER BY layer, table_name, run_id DESC;

-- Per-layer rollup: volume, reject rate, failure rate, last activity.
CREATE OR REPLACE VIEW audit.pipeline_metrics AS
SELECT
    layer,
    count(*) AS runs,
    sum(rows_read) AS rows_read,
    sum(rows_loaded) AS rows_loaded,
    sum(rows_rejected) AS rows_rejected,
    CASE WHEN sum(rows_read) > 0
         THEN round(100.0 * sum(rows_rejected) / sum(rows_read), 2)
         ELSE 0 END AS reject_rate_pct,
    round(100.0 * count(*) FILTER (WHERE status <> 'success')
          / count(*), 2) AS failure_rate_pct,
    round(avg(duration_ms)) AS avg_duration_ms,
    max(finished_at) AS last_finished_at
FROM audit.load_runs
GROUP BY layer;

-- Freshness: how far the incremental watermark trails the newest bronze
-- order date, and the newest order date present in gold.
CREATE OR REPLACE VIEW audit.data_freshness AS
SELECT
    (SELECT max(silver.parse_yyyymmdd(order_date))
     FROM bronze.crm_sales) AS newest_bronze_order_date,
    (SELECT watermark_value FROM audit.watermarks
     WHERE source_table = 'bronze.crm_sales') AS sales_watermark,
    (SELECT max(order_date) FROM gold.fact_sales) AS newest_gold_order_date,
    (SELECT max(silver.parse_yyyymmdd(order_date)) FROM bronze.crm_sales)
        - (SELECT watermark_value FROM audit.watermarks
           WHERE source_table = 'bronze.crm_sales') AS watermark_lag_days;
