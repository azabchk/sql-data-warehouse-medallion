-- Simple RFM-style segments over identified customers.
WITH c AS (
    SELECT customer_id, max(invoice_date) AS last_dt,
           count(DISTINCT invoice) AS freq, sum(line_amount) AS monetary
    FROM silver.invoice_lines
    WHERE customer_id IS NOT NULL
    GROUP BY 1
)
SELECT CASE WHEN last_dt >= TIMESTAMP '2011-09-09' AND freq >= 10
                THEN 'champions'
            WHEN freq >= 5 THEN 'loyal'
            WHEN freq = 1 THEN 'one-time'
            ELSE 'regular' END AS segment,
       count(*) AS customers,
       round(sum(monetary), 2) AS net_revenue_gbp
FROM c
GROUP BY 1
ORDER BY 2 DESC;
