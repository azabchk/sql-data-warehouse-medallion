-- Business question: how is revenue trending month over month?
-- Rows with an unparseable order_date (30 in the demo data, nulled in
-- silver) are excluded here and counted in the quality checks instead.
SELECT
    date_trunc('month', order_date)::DATE AS month,
    count(*) AS order_lines,
    sum(quantity) AS units,
    sum(sales_amount) AS revenue
FROM gold.fact_sales
WHERE order_date IS NOT NULL
GROUP BY 1
ORDER BY 1;
