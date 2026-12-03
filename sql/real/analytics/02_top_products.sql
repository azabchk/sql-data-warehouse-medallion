-- Top merchandise products by gross sales revenue (GBP).
SELECT dp.stock_code, dp.description,
       round(sum(f.line_amount), 2) AS gross_revenue_gbp
FROM gold.fact_sales f
JOIN gold.dim_products dp ON dp.product_key = f.product_key
GROUP BY 1, 2
ORDER BY 3 DESC
LIMIT 10;
