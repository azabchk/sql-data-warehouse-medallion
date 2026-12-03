# Evidence pack

Every headline number and where it is proven. Synthetic and real
numbers are kept separate; real data has no ground truth, so no
detection-rate claim is made for it.

| Claim | Evidence |
|---|---|
| 414/414 injected defects detected (synthetic) | `scripts/defect_report.py` gate in CI; README table |
| Holdout blind test 537/537, 0 FP, fresh seed 20261204 (before-fix 479/537 = 89.2%) | `scripts/holdout_evaluation.py`, `docs/holdout_evaluation.md` |
| 25/25 data-quality checks | `sql/quality/quality_checks.sql` via `scripts/run_quality_checks.py` in CI |
| 1M-row benchmark, index timings | `docs/benchmarks.md`, ADR 0003 |
| Real: 1,067,371 bronze = 1,023,844 silver + 43,527 quarantine | `scripts/run_real_pipeline.py` asserts row accounting; `docs/real_data.md` |
| Real net revenue £18,927,399.05 reconciled bronze→gold | `docs/real_data.md` before/after; monthly analytics sum to same total |
| CI green | GitHub Actions badge in README; real pipeline also in `.github/workflows/real-data.yml` (manual/weekly) |
| Catalog completeness | `scripts/validate_catalog.py` gate in CI |

Pending (needs Ahmed / time, not faked): walkthrough video, LinkedIn
post, longer commit history over weeks, production deployment.
