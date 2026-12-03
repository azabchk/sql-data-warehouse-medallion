-- Create the medallion schemas plus audit and quarantine.
-- Idempotent: safe to re-run. Audit/quarantine tables are created once and
-- preserved across pipeline re-runs so load history accumulates.
CREATE SCHEMA IF NOT EXISTS bronze;
CREATE SCHEMA IF NOT EXISTS silver;
CREATE SCHEMA IF NOT EXISTS gold;
CREATE SCHEMA IF NOT EXISTS audit;
CREATE SCHEMA IF NOT EXISTS quarantine;

-- One row per table load: what was read, loaded, rejected, how long it
-- took, and whether it succeeded. batch_id groups one pipeline run.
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

-- High-water mark per incrementally loaded source.
CREATE TABLE IF NOT EXISTS audit.watermarks (
    source_table    TEXT PRIMARY KEY,
    watermark_value DATE NOT NULL,
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Every row the silver load refuses, with the reason and the raw payload.
-- Nothing is silently dropped: rejects are inspectable and countable.
CREATE TABLE IF NOT EXISTS quarantine.rejected_rows (
    reject_id   BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source_table TEXT NOT NULL,
    business_key TEXT,
    reason      TEXT NOT NULL,
    payload     JSONB NOT NULL,
    rejected_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
