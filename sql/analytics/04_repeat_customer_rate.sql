-- Business question: what share of buying customers come back?
WITH per_customer AS (
    SELECT customer_key, count(DISTINCT order_number) AS orders
    FROM gold.fact_sales
    GROUP BY customer_key
)
SELECT
    count(*) AS buying_customers,
    count(*) FILTER (WHERE orders > 1) AS repeat_customers,
    round(100.0 * count(*) FILTER (WHERE orders > 1) / count(*), 2)
        AS repeat_customer_rate_pct,
    round(avg(orders), 2) AS avg_orders_per_customer
FROM per_customer;
