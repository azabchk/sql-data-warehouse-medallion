-- Business question: which products drive the most revenue?
SELECT
    p.product_number,
    p.product_name,
    p.category,
    count(*) AS order_lines,
    sum(f.quantity) AS units,
    sum(f.sales_amount) AS revenue
FROM gold.fact_sales f
JOIN gold.dim_products p ON p.product_key = f.product_key
GROUP BY p.product_number, p.product_name, p.category
ORDER BY revenue DESC
LIMIT 10;
