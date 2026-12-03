# Runbook

## Daily operation

1. `./scripts/run_pipeline.sh` — contract validation, bronze → silver →
   gold, quality gate, defect report. Non-zero exit = do not publish.
2. Or trigger the Airflow DAG `sql_data_warehouse_medallion`
   (`docker compose --profile airflow up airflow`), which runs the same
   steps with retries and writes the observability report.
3. Check `reports/observability.html` (or `audit.pipeline_metrics` /
   `audit.data_freshness`): reject rate, failure rate, watermark lag.

## If the pipeline fails

- **Contract validation fails**: the source file drifted (renamed/extra
  column, new accepted value). Do not edit the contract to make it pass
  silently — confirm the change with the source owner, then update
  `contracts/<source>.yml` and the bronze DDL together.
- **Quality gate fails**: read the FAIL lines; compare
  `quarantine.rejected_rows` by reason against the last run
  (`audit.latest_loads`). A reject-rate spike usually means a bad
  source file, not a warehouse bug.
- **Load crashes mid-run**: procedures contain no `COMMIT`; wrap calls
  in a transaction (psql default per-statement, or explicit
  `BEGIN … COMMIT`) so a failure rolls back data and watermark
  together. Re-running the full pipeline is always safe (idempotent).
- **Late file arrived** with dates below the watermark: load it into
  bronze, then `CALL silver.backfill_sales(DATE '…', DATE '…')` for
  its date range. Idempotent; safe to repeat.

## Adding a new source

1. **Contract first**: add `contracts/<source>.yml` (columns, types,
   nullable, accepted values) and a sample file under `datasets/`.
2. **Bronze**: add an all-TEXT table in `sql/bronze/01_ddl_bronze.sql`
   and a `\copy` line in `sql/bronze/02_load_bronze.sql`; extend the
   bronze audit insert.
3. **Silver**: add the typed table to `sql/silver/01_ddl_silver.sql`
   and a load block in `silver.load_silver()` following the existing
   pattern: quarantine rejects with a reason (never silently filter),
   dedupe with `row_number()`, safe-parse with
   `silver.parse_integer/parse_numeric/parse_yyyymmdd`, audit row at
   the end. Reject precedence: duplicates → orphans → value rules, so
   each refused row is quarantined exactly once.
4. **Gold**: expose it in `sql/gold/01_ddl_gold.sql` (dimension view or
   fact join) with surrogate keys; document lineage in
   `docs/lineage.md` and grain/freshness in `docs/data_catalog.md`.
5. **Checks**: add quality checks to `sql/quality/quality_checks.sql`
   (uniqueness, referential integrity, reconciliation) and tests to
   `tests/`; if the generator injects defects for it, extend
   `datasets/defect_manifest.json` handling in
   `scripts/defect_report.py`.
6. **Orchestration**: add psql tasks to
   `airflow/dags/warehouse_pipeline_dag.py` and the file list in
   `scripts/run_pipeline.sh` + CI, in layer order.
7. Run the full pipeline, quality gate, defect report, holdout
   evaluation, and pytest before merging.
