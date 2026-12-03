# Changelog

## v2.1.4 — 2026-12-03

Final presentation polish; no pipeline or number changes.

- Limitations now state the honest bound: quarantine precision
  audited 100/100 (scripted independent audit), recall on real data
  not fully measurable, mitigated by row-accounting reconciliation
  and blind tests.
- Audit sample published: `docs/audit_sample.csv` (100 rows, invoice
  numbers partially masked, stratified 25/reason, seed 20261203),
  generated via `audit_quarantine.py --csv`.
- Visual pack from real outputs only: pipeline-run GIF rendered
  frame-by-frame from an actual captured run log, committed
  observability HTML sample, and a real alert JSON payload sample.
- Header wording precision: revenue matches "to the penny under the
  warehouse's 2-decimal rounding".

## v2.1.3 — 2026-12-03

- Scripted independent audit of real-data quarantine
  (`scripts/audit_quarantine.py`, explicitly not a human manual
  audit): parses the raw UCI workbook with stdlib only, re-derives
  all quarantine decisions, balanced seeded sample of 100 quarantined
  rows (25 per sub-reason) re-checked against the raw source —
  100/100 confirmed, population counts reproduced exactly. Table and
  scope caveats in `docs/real_data.md`; summary in README.
- £0.02 sub-penny explanation restated next to the README money
  equation; clean-reproduction 44.9 s clarified to exclude the UCI
  download (synthetic pipeline only).
- Tests: 43 passed (2 new audit classifier/sampler tests).

## v2.1.2 — 2026-12-03

Presentation + duplicate-decision audit; no pipeline or number changes.

- MIT `LICENSE` added and referenced from the README (UCI data
  remains CC BY 4.0, downloaded, never committed).
- README and repo description now lead with the strongest evidence —
  real UCI net revenue £18,927,399.05 independently verified, blind
  test 89.2% → 537/537 — and the 414/414 injected-defect result is
  labelled what it is: a design test.
- Static coverage badge removed; coverage is measured in CI and
  published as the `coverage.xml` artifact, so it cannot go stale.
- Exact duplicates split with real counts ([ADR 0008](docs/adr/0008-exact-duplicates.md)):
  22,523 cross-sheet sheet-overlap rows (£377,488.45) vs 11,812
  within-sheet repeats (£54,228.42); keeping the within-sheet repeats
  would put net revenue at £18,981,261.50 (+0.28%).

## v2.1.1 — 2026-12-03

Consistency + verification polish; no pipeline or demo-number changes.

- README audit: blind-test section now shows before/after (89.2% →
  537/537 fresh seed, gaps closed), quarantine analysis table and
  money equation for real data, performance section (1M-row
  EXPLAIN ANALYZE before/after indexes), UCI row counts alongside
  synthetic, stale counts fixed (25 checks / 41 tests everywhere).
- : independent stdlib recomputation
  of UCI net revenue from raw CSV — agrees to the penny
  (£18,927,399.05 at 2dp price rounding; £0.02 sub-penny gap
  documented).
- Clean reproduction verified: fresh clone of the public repo ran
  the synthetic pipeline in 44.9 s with identical headline numbers
  (recorded in docs/evidence-pack.md).
- Catalog: actual real-data row counts, CC BY attribution,
  missing-customer handling note.

## v2.1.0 — 2026-12-03

Real-data mode: the medallion pipeline now also runs on the UCI
Online Retail II dataset (Chen, D. (2012), DOI 10.24432/C5CG6D,
CC BY 4.0), in a separate database with separate make targets; the
synthetic demo and its numbers are unchanged.

- `scripts/download_real_data.py`: downloads the UCI zip (SHA-256
  recorded), converts both Excel sheets to bronze CSV with
  source_sheet/row_number metadata. Raw data gitignored.
- `scripts/run_real_pipeline.py` + `sql/real/`: bronze raw with
  batch_id/ingested_at, silver typed with quarantine reasons
  (exact duplicates incl. the sheets' December-2010 overlap,
  non-product stock codes enumerated from the data, negative-quantity
  adjustments), cancellations kept as flagged `fact_returns`,
  missing Customer ID mapped to Unknown/Guest key -1, gold star
  schema, reconciliation gates asserted.
- Silver loads incrementally in two invoice-date batches
  (watermark): 502,938 then 564,433 rows read.
- Full run: 1,067,371 bronze → 1,023,844 silver, 43,527 quarantined,
  5,876 customers, 4,972 products, net revenue £18,927,399.05.
  Details and limitations in `docs/real_data.md`.
- Unit tests for the mapper/cleaning rules on a committed fixture;
  CI does not download the dataset.
- Closed the five v2.0 holdout gaps (ship-before-order, duplicate
  emails, zero price, unknown category, future created date) with
  silver quarantine rules + 5 new quality checks (25 total);
  re-measured on a fresh seed: 537/537, 0 false positives
  (before-fix 479/537 = 89.2% kept documented).
- Real analytics (monthly/RFM/cohort/top products) reconciled to
  net revenue; least-privilege roles; ADRs 0004-0007; cloud mapping,
  evidence pack, interview guide; catalog completeness CI gate;
  alert-threshold logic with tested exit code; pinned dependencies;
  manual/weekly GitHub workflow for the full real pipeline.
- Tests: 41 passed.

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
