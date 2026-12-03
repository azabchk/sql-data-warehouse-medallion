-- Data-quality checks. Each row: check_name, status (PASS/FAIL), details.
-- The Python runner (scripts/run_quality_checks.py) executes this file and
-- exits non-zero if any check fails.
SELECT 'bronze_customers_loaded' AS check_name,
       CASE WHEN count(*) > 0 THEN 'PASS' ELSE 'FAIL' END AS status,
       count(*)::TEXT || ' rows' AS details
FROM bronze.crm_customers
UNION ALL
SELECT 'silver_customers_no_duplicate_ids',
       CASE WHEN count(*) = 0 THEN 'PASS' ELSE 'FAIL' END,
       count(*)::TEXT || ' duplicate ids'
FROM (SELECT customer_id FROM silver.crm_customers
      GROUP BY customer_id HAVING count(*) > 1) d
UNION ALL
SELECT 'silver_customers_no_null_ids',
       CASE WHEN count(*) = 0 THEN 'PASS' ELSE 'FAIL' END,
       count(*)::TEXT || ' null ids'
FROM silver.crm_customers WHERE customer_id IS NULL
UNION ALL
SELECT 'silver_customers_gender_standardized',
       CASE WHEN count(*) = 0 THEN 'PASS' ELSE 'FAIL' END,
       count(*)::TEXT || ' non-standard gender values'
FROM silver.crm_customers WHERE gender NOT IN ('Male', 'Female', 'Unknown')
UNION ALL
SELECT 'silver_products_no_duplicate_keys',
       CASE WHEN count(*) = 0 THEN 'PASS' ELSE 'FAIL' END,
       count(*)::TEXT || ' duplicate product keys'
FROM (SELECT product_key FROM silver.crm_products
      GROUP BY product_key HAVING count(*) > 1) d
UNION ALL
SELECT 'silver_products_cost_non_negative',
       CASE WHEN count(*) = 0 THEN 'PASS' ELSE 'FAIL' END,
       count(*)::TEXT || ' negative costs'
FROM silver.crm_products WHERE cost < 0
UNION ALL
SELECT 'silver_sales_amount_consistent',
       CASE WHEN count(*) = 0 THEN 'PASS' ELSE 'FAIL' END,
       count(*)::TEXT || ' rows where amount <> quantity * price'
FROM silver.crm_sales WHERE sales_amount <> quantity * price
UNION ALL
SELECT 'silver_sales_no_orphan_customers',
       CASE WHEN count(*) = 0 THEN 'PASS' ELSE 'FAIL' END,
       count(*)::TEXT || ' orphan customer references'
FROM silver.crm_sales s
LEFT JOIN silver.crm_customers c ON c.customer_id = s.customer_id
WHERE c.customer_id IS NULL
UNION ALL
SELECT 'silver_sales_no_orphan_products',
       CASE WHEN count(*) = 0 THEN 'PASS' ELSE 'FAIL' END,
       count(*)::TEXT || ' orphan product references'
FROM silver.crm_sales s
LEFT JOIN silver.crm_products p ON p.product_key = s.product_key
WHERE p.product_key IS NULL
UNION ALL
SELECT 'silver_demographics_no_future_birth_dates',
       CASE WHEN count(*) = 0 THEN 'PASS' ELSE 'FAIL' END,
       count(*)::TEXT || ' future birth dates'
FROM silver.erp_customer_demographics WHERE birth_date > current_date
UNION ALL
SELECT 'gold_dim_customers_matches_silver',
       CASE WHEN (SELECT count(*) FROM gold.dim_customers)
               = (SELECT count(*) FROM silver.crm_customers)
            THEN 'PASS' ELSE 'FAIL' END,
       (SELECT count(*) FROM gold.dim_customers)::TEXT || ' dimension rows'
UNION ALL
SELECT 'gold_dim_products_matches_silver_current',
       CASE WHEN (SELECT count(*) FROM gold.dim_products)
               = (SELECT count(*) FROM silver.crm_products WHERE end_date IS NULL)
            THEN 'PASS' ELSE 'FAIL' END,
       (SELECT count(*) FROM gold.dim_products)::TEXT || ' dimension rows'
UNION ALL
SELECT 'gold_fact_sales_matches_silver',
       CASE WHEN (SELECT count(*) FROM gold.fact_sales)
               = (SELECT count(*) FROM silver.crm_sales)
            THEN 'PASS' ELSE 'FAIL' END,
       (SELECT count(*) FROM gold.fact_sales)::TEXT || ' fact rows'
UNION ALL
SELECT 'gold_fact_no_null_keys',
       CASE WHEN count(*) = 0 THEN 'PASS' ELSE 'FAIL' END,
       count(*)::TEXT || ' fact rows with null surrogate keys'
FROM gold.fact_sales WHERE customer_key IS NULL OR product_key IS NULL
UNION ALL
SELECT 'gold_fact_revenue_positive',
       CASE WHEN coalesce(sum(sales_amount), 0) > 0 THEN 'PASS' ELSE 'FAIL' END,
       'total revenue ' || coalesce(sum(sales_amount), 0)::TEXT
FROM gold.fact_sales
UNION ALL
SELECT 'quarantine_orphan_sales_captured',
       CASE WHEN count(*) = 80 THEN 'PASS' ELSE 'FAIL' END,
       count(*)::TEXT || ' orphan sales quarantined with reason'
FROM quarantine.rejected_rows
WHERE source_table = 'bronze.crm_sales'
  AND reason IN ('orphan_customer', 'orphan_product')
UNION ALL
SELECT 'quarantine_total_rejects_accounted',
       CASE WHEN count(*) = 210 THEN 'PASS' ELSE 'FAIL' END,
       count(*)::TEXT || ' total rejected rows in quarantine'
FROM quarantine.rejected_rows
UNION ALL
SELECT 'reconciliation_bronze_sales_to_gold_rows',
       CASE WHEN (SELECT count(*) FROM bronze.crm_sales)
                 - (SELECT count(*) FROM quarantine.rejected_rows
                     WHERE source_table = 'bronze.crm_sales')
               = (SELECT count(*) FROM gold.fact_sales)
            THEN 'PASS' ELSE 'FAIL' END,
       'bronze sales minus quarantined = gold fact rows'
UNION ALL
SELECT 'reconciliation_bronze_to_gold_revenue',
       CASE WHEN expected.total = (SELECT sum(fact_sales.sales_amount) FROM gold.fact_sales)
            THEN 'PASS' ELSE 'FAIL' END,
       'expected ' || expected.total::TEXT || ' from bronze (deduped, orphans excluded, amounts recomputed)'
FROM (
    SELECT sum(CASE WHEN amt IS NULL OR amt <= 0 OR amt <> qty * price
                    THEN qty * price ELSE amt END) AS total
    FROM (
        SELECT nullif(btrim(s.sales_amount), '')::NUMERIC AS amt,
               coalesce(nullif(btrim(s.quantity), '')::INTEGER, 0) AS qty,
               abs(coalesce(nullif(btrim(s.price), '')::NUMERIC, 0)) AS price,
               row_number() OVER (PARTITION BY btrim(s.order_number), btrim(s.product_key)
                   ORDER BY s.customer_id) AS rn
        FROM bronze.crm_sales s
        WHERE EXISTS (SELECT 1 FROM silver.crm_customers c
                      WHERE c.customer_id = nullif(btrim(s.customer_id), '')::INTEGER)
          AND EXISTS (SELECT 1 FROM silver.crm_products p
                      WHERE p.product_key = btrim(s.product_key))
    ) deduped WHERE rn = 1
) expected
UNION ALL
SELECT 'audit_log_populated',
       CASE WHEN count(*) >= 16 THEN 'PASS' ELSE 'FAIL' END,
       count(*)::TEXT || ' load runs recorded in audit.load_runs'
FROM audit.load_runs
WHERE status = 'success'
UNION ALL
SELECT 'silver_sales_no_ship_before_order',
       CASE WHEN count(*) = 0 THEN 'PASS' ELSE 'FAIL' END,
       count(*)::TEXT || ' rows shipped before ordering'
FROM silver.crm_sales WHERE ship_date < order_date
UNION ALL
SELECT 'silver_customers_no_duplicate_emails',
       CASE WHEN count(*) = 0 THEN 'PASS' ELSE 'FAIL' END,
       count(*)::TEXT || ' duplicate emails'
FROM (SELECT email FROM silver.crm_customers WHERE email IS NOT NULL
      GROUP BY email HAVING count(*) > 1) d
UNION ALL
SELECT 'silver_sales_no_zero_price',
       CASE WHEN count(*) = 0 THEN 'PASS' ELSE 'FAIL' END,
       count(*)::TEXT || ' zero-price rows'
FROM silver.crm_sales WHERE price = 0
UNION ALL
SELECT 'gold_products_all_categorized',
       CASE WHEN count(*) = 0 THEN 'PASS' ELSE 'FAIL' END,
       count(*)::TEXT || ' products without category'
FROM gold.dim_products WHERE category IS NULL
UNION ALL
SELECT 'silver_customers_no_future_created_dates',
       CASE WHEN count(*) = 0 THEN 'PASS' ELSE 'FAIL' END,
       count(*)::TEXT || ' future created dates'
FROM silver.crm_customers WHERE created_date > current_date;
