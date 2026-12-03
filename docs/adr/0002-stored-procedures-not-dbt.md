# ADR 0002: Stored procedures instead of dbt (for this project)

Status: accepted

## Context
dbt is the common choice for warehouse transformations, and I use it in
other projects. This project's goal is different: demonstrate raw SQL
data-warehouse engineering — DDL design, procedural loads, quarantine,
audit logging, watermark increments, SCD Type 2 merges — with no
framework between the reader and the SQL.

## Decision
Pure SQL scripts plus PL/pgSQL stored procedures
(`silver.load_silver()`, `silver.load_sales_incremental()`,
`gold.load_dim_customers_scd2()`), orchestrated by a shell script locally
and GitHub Actions in CI. Data-quality checks are SQL with a thin Python
runner that gates on exit code.

## Consequences
- Every transformation is inspectable SQL; no Jinja or adapter layer.
- I own the orchestration, idempotency, and audit trail myself — more
  code, but it is exactly the skill this portfolio piece demonstrates.
- Trade-off: no dbt docs lineage graph or built-in test framework;
  mitigated with `docs/data_flow.md`, `docs/data_catalog.md`, and the
  defect-detection report.
- A dbt version of the silver/gold models is a natural next step.
