-- Business question: what is an average order worth, overall and by
-- marital-status segment?
SELECT
    c.marital_status,
    count(DISTINCT f.order_number) AS orders,
    sum(f.sales_amount) AS revenue,
    round(sum(f.sales_amount) / count(DISTINCT f.order_number), 2)
        AS avg_order_value
FROM gold.fact_sales f
JOIN gold.dim_customers c ON c.customer_key = f.customer_key
GROUP BY c.marital_status

UNION ALL

SELECT
    'ALL',
    count(DISTINCT order_number),
    sum(sales_amount),
    round(sum(sales_amount) / count(DISTINCT order_number), 2)
FROM gold.fact_sales
ORDER BY avg_order_value DESC;
