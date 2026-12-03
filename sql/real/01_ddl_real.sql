-- Real-data mode (v2.1): UCI Online Retail II in its OWN database
-- (warehouse_real), so the synthetic demo numbers can never be touched.
-- Same medallion patterns as the demo: bronze raw TEXT + ingest
-- metadata, silver typed/cleaned, quarantine with reasons, audit log.
CREATE SCHEMA IF NOT EXISTS bronze;
CREATE SCHEMA IF NOT EXISTS silver;
CREATE SCHEMA IF NOT EXISTS gold;
CREATE SCHEMA IF NOT EXISTS audit;
CREATE SCHEMA IF NOT EXISTS quarantine;

DROP TABLE IF EXISTS bronze.invoice_lines CASCADE;
CREATE TABLE bronze.invoice_lines (
    invoice      TEXT,
    stock_code   TEXT,
    description  TEXT,
    quantity     TEXT,
    invoice_date TEXT,
    price        TEXT,
    customer_id  TEXT,
    country      TEXT,
    source_sheet TEXT NOT NULL,
    batch_id     UUID NOT NULL,
    ingested_at  TIMESTAMPTZ NOT NULL,
    row_number   BIGINT NOT NULL
);

DROP TABLE IF EXISTS silver.invoice_lines CASCADE;
CREATE TABLE silver.invoice_lines (
    invoice         TEXT NOT NULL,
    stock_code      TEXT NOT NULL,
    description     TEXT,
    quantity        INTEGER NOT NULL,
    invoice_date    TIMESTAMP NOT NULL,
    price           NUMERIC(12, 2) NOT NULL,
    customer_id     INTEGER,
    country         TEXT,
    is_cancellation BOOLEAN NOT NULL,
    is_zero_price   BOOLEAN NOT NULL,
    line_amount     NUMERIC(14, 2) NOT NULL,
    source_sheet    TEXT NOT NULL,
    source_row_number BIGINT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit.load_runs (
    run_id        BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    batch_id      UUID NOT NULL,
    layer         TEXT NOT NULL,
    table_name    TEXT NOT NULL,
    rows_read     BIGINT NOT NULL,
    rows_loaded   BIGINT NOT NULL,
    rows_rejected BIGINT NOT NULL DEFAULT 0,
    started_at    TIMESTAMPTZ NOT NULL,
    finished_at   TIMESTAMPTZ NOT NULL,
    duration_ms   BIGINT NOT NULL,
    status        TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit.watermarks (
    source_table    TEXT PRIMARY KEY,
    watermark_value TIMESTAMP NOT NULL,
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

DROP TABLE IF EXISTS quarantine.rejected_rows CASCADE;
CREATE TABLE quarantine.rejected_rows (
    reject_id   BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source_table TEXT NOT NULL,
    business_key TEXT,
    reason      TEXT NOT NULL,
    payload     JSONB NOT NULL,
    rejected_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
