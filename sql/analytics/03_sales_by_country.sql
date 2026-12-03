-- Business question: where are our customers, and what is each
-- country's revenue share?
SELECT
    c.country,
    count(DISTINCT c.customer_key) AS customers,
    count(*) AS order_lines,
    sum(f.sales_amount) AS revenue,
    round(100.0 * sum(f.sales_amount)
          / sum(sum(f.sales_amount)) OVER (), 2) AS revenue_share_pct
FROM gold.fact_sales f
JOIN gold.dim_customers c ON c.customer_key = f.customer_key
GROUP BY c.country
ORDER BY revenue DESC;
