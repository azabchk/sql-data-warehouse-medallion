# Cloud mapping (analysis only — nothing here is deployed)

How each local piece maps to managed cloud equivalents, and what
would change. This is a design exercise, not a claim of cloud use.

| Local (this repo) | Snowflake | BigQuery | Databricks |
|---|---|---|---|
| Bronze TEXT tables + COPY | Stage + COPY INTO, VARIANT for raw | GCS + external table / load job | Delta bronze table, Auto Loader |
| Silver stored procedures | SQL tasks / dbt models | dbt / Dataform | Delta silver + DLT expectations |
| Quarantine table | Quarantine table + stream | Quarantine dataset | DLT quarantine / expectations |
| Audit load_runs + watermarks | Task history + audit table | INFORMATION_SCHEMA.JOBS + audit table | Workflow run history + audit table |
| Gold views (star schema) | Dynamic tables / views | Materialized views | Delta gold + Unity Catalog |
| Airflow DAG (optional) | Tasks + streams | Cloud Composer / Workflows | Workflows |
| GitHub Actions CI gates | dbt CI + Snowflake CLI | dbt CI | Asset Bundles CI |
| Roles loader/transformer/analyst | RBAC roles | IAM + dataset ACLs | Unity Catalog grants |

What would change first in production: object-storage landing with
immutable raw files, secrets via a manager (no compose defaults),
partitioning/clustering on invoice_date at real volume, cost
controls, and PII handling for customer identifiers.
