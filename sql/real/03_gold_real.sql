-- Gold star schema for real data. Missing customer_id maps to the
-- Unknown/Guest member with key -1 (documented choice: quarantining
-- those lines would lose roughly a quarter of revenue).
-- fact_sales = merchandise sales, fact_returns = cancellations,
-- fact_invoice_lines = both, flagged. Revenue is GBP; net revenue is
-- fact_sales + fact_returns (returns carry negative line_amount).
DROP VIEW IF EXISTS gold.fact_returns CASCADE;
DROP VIEW IF EXISTS gold.fact_sales CASCADE;
DROP VIEW IF EXISTS gold.fact_invoice_lines CASCADE;
DROP VIEW IF EXISTS gold.dim_customers CASCADE;
DROP VIEW IF EXISTS gold.dim_products CASCADE;

CREATE VIEW gold.dim_customers AS
SELECT -1 AS customer_key, NULL::INTEGER AS customer_id,
       'Unknown/Guest' AS customer_label, 'Unknown' AS country,
       NULL::TIMESTAMP AS first_invoice_date,
       NULL::TIMESTAMP AS last_invoice_date
UNION ALL
SELECT row_number() OVER (ORDER BY customer_id) AS customer_key,
       customer_id,
       'Customer ' || customer_id AS customer_label,
       mode() WITHIN GROUP (ORDER BY country) AS country,
       min(invoice_date) AS first_invoice_date,
       max(invoice_date) AS last_invoice_date
FROM silver.invoice_lines
WHERE customer_id IS NOT NULL
GROUP BY customer_id;

CREATE VIEW gold.dim_products AS
SELECT row_number() OVER (ORDER BY stock_code) AS product_key,
       stock_code,
       mode() WITHIN GROUP (ORDER BY description) AS description,
       count(DISTINCT description) AS description_variants,
       min(invoice_date) AS first_seen_date,
       max(invoice_date) AS last_seen_date
FROM silver.invoice_lines
GROUP BY stock_code;

CREATE VIEW gold.fact_invoice_lines AS
SELECT s.invoice,
       coalesce(dc.customer_key, -1) AS customer_key,
       dp.product_key,
       s.invoice_date,
       s.quantity,
       s.price,
       s.line_amount,
       s.is_cancellation,
       s.is_zero_price,
       s.country
FROM silver.invoice_lines s
LEFT JOIN gold.dim_customers dc ON dc.customer_id = s.customer_id
JOIN gold.dim_products dp ON dp.stock_code = s.stock_code;

CREATE VIEW gold.fact_sales AS
SELECT * FROM gold.fact_invoice_lines WHERE NOT is_cancellation;

CREATE VIEW gold.fact_returns AS
SELECT * FROM gold.fact_invoice_lines WHERE is_cancellation;
