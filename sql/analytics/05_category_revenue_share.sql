-- Business question: how concentrated is revenue by product category?
SELECT
    p.category,
    p.subcategory,
    count(*) AS order_lines,
    sum(f.sales_amount) AS revenue,
    round(100.0 * sum(f.sales_amount)
          / sum(sum(f.sales_amount)) OVER (), 2) AS revenue_share_pct
FROM gold.fact_sales f
JOIN gold.dim_products p ON p.product_key = f.product_key
GROUP BY p.category, p.subcategory
ORDER BY revenue DESC;
