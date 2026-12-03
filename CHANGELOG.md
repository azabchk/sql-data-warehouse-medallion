# Changelog

## v2.0.0 — 2026-12-03

Raised from a strong tutorial-adjacent project to a production-shaped
one, driven by external review (council ratings 7–8/10 for v1):

- **Scale benchmark** (`scripts/benchmark_scale.py`): 1M sales rows
  through the real pipeline, per-layer timings, EXPLAIN ANALYZE
  before/after indexes, results in `docs/benchmarks.md`.
  Partitioning evaluated and rejected with numbers (ADR 0003).
- **Holdout blind evaluation** (`scripts/holdout_evaluation.py`):
  separately seeded unseen defect types; 479/537 detected (89.2%
  recall), 0 false positives; five known gaps documented in
  `docs/holdout_evaluation.md`. Runs as a CI gate.
- **Analytics layer**: 6 business queries (`sql/analytics/`) with
  real results (`docs/analytics.md`) and a revenue chart generated
  from gold data (`docs/assets/monthly_revenue.svg`).
- **Business impact** quantified: quarantined sales would have
  inflated revenue by 321,429.48 (0.99%).
- **Data contracts**: YAML per source (`contracts/`) +
  schema-drift validator gate.
- **Backfill**: `silver.backfill_sales(start, end)`, idempotent,
  for late-arriving data below the watermark.
- **Orchestration**: optional Airflow DAG (daily, retries=2,
  backfill params) + Compose profile; verified importing under
  Airflow 2.9.3. Core pipeline still Airflow-free.
- **Observability**: metrics/freshness views, HTML + Markdown
  report script, CI artifact upload.
- **Hardening**: safe parsers (non-numeric ids/amounts quarantined,
  not crashing), `invalid_quantity` and `future_order_date`
  quarantine rules, watermark capped at `current_date`, SCD2
  timestamps via `clock_timestamp()`, CASCADE drops so the pipeline
  re-runs cleanly with observability views present.
- **Quality tooling**: Ruff + SQLFluff in CI, pytest coverage
  (31 tests, 78% script coverage), `.env.example`, local-dev-only
  credential notes.
- **Docs**: column-level lineage, ERD, grain/freshness/SLA catalog,
  runbook (failure handling + adding a new source).

Default demo numbers unchanged from v1: 1,000 customers / 120
products / 5,000 sales, revenue 32,506,939.38, 414/414 known defects,
210 quarantined, 20/20 quality checks.

## v1.0.0 — 2026-12-03

Initial release: PostgreSQL medallion bronze/silver/gold, star
schema, quarantine with reasons, audit log, incremental watermark,
SCD Type 2, bronze→gold reconciliation, 20 quality checks, 12 tests,
414/414 injected defects detected, CI green.
