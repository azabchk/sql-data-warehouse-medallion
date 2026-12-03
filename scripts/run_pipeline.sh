#!/usr/bin/env bash
# Run the full medallion pipeline end to end:
# schemas -> bronze DDL/load -> silver DDL/load -> gold views -> quality checks.
set -euo pipefail
cd "$(dirname "$0")/.."

docker compose up -d --wait

# Postgres restarts once during first-time initialization; wait until it
# actually accepts queries, not just until the healthcheck first passes.
for _ in $(seq 1 30); do
  if docker compose exec -T warehouse \
       psql -U warehouse -d warehouse -tAc 'SELECT 1' >/dev/null 2>&1; then
    break
  fi
  sleep 2
done

run_sql() {
  echo ">> $1"
  docker compose exec -T -w /project warehouse \
    psql -v ON_ERROR_STOP=1 -U warehouse -d warehouse -f "$1"
}

echo ">> Data contracts (schema-drift gate)"
if python3 -c "import yaml" 2>/dev/null; then
  python3 scripts/validate_contracts.py
else
  echo "NOTE: PyYAML not found on host; skipping contract validation."
  echo "Install requirements-dev.txt to enable it locally."
fi

run_sql sql/00_init_schemas.sql
run_sql sql/bronze/01_ddl_bronze.sql
run_sql sql/bronze/02_load_bronze.sql
run_sql sql/silver/01_ddl_silver.sql
run_sql sql/silver/02_load_silver.sql
run_sql sql/silver/03_backfill.sql
run_sql sql/gold/01_ddl_gold.sql
run_sql sql/observability/01_observability_views.sql

echo ">> Row counts"
docker compose exec -T warehouse psql -U warehouse -d warehouse -c "
SELECT 'bronze.crm_customers' AS table_name, count(*) FROM bronze.crm_customers
UNION ALL SELECT 'bronze.crm_products', count(*) FROM bronze.crm_products
UNION ALL SELECT 'bronze.crm_sales', count(*) FROM bronze.crm_sales
UNION ALL SELECT 'silver.crm_customers', count(*) FROM silver.crm_customers
UNION ALL SELECT 'silver.crm_products', count(*) FROM silver.crm_products
UNION ALL SELECT 'silver.crm_sales', count(*) FROM silver.crm_sales
UNION ALL SELECT 'gold.dim_customers', count(*) FROM gold.dim_customers
UNION ALL SELECT 'gold.dim_products', count(*) FROM gold.dim_products
UNION ALL SELECT 'gold.fact_sales', count(*) FROM gold.fact_sales
ORDER BY 1;"

echo ">> Data-quality checks (gate: non-zero exit on any FAIL)"
if python3 -c "import psycopg2" 2>/dev/null; then
  python3 scripts/run_quality_checks.py
  python3 scripts/defect_report.py
else
  docker compose exec -T -w /project warehouse \
    psql -v ON_ERROR_STOP=1 -U warehouse -d warehouse \
    -f sql/quality/quality_checks.sql
  echo "NOTE: psycopg2 not found on host; printed checks without gating."
  echo "Install requirements-dev.txt to enable the failing gate locally."
fi

echo "Pipeline finished successfully."
