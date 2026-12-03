-- Cohort retention: customers active again the month after first order.
WITH firsts AS (
    SELECT customer_id, date_trunc('month', min(invoice_date)) AS cohort
    FROM silver.invoice_lines
    WHERE customer_id IS NOT NULL AND NOT is_cancellation
    GROUP BY 1
), act AS (
    SELECT DISTINCT customer_id, date_trunc('month', invoice_date) AS m
    FROM silver.invoice_lines
    WHERE customer_id IS NOT NULL AND NOT is_cancellation
)
SELECT to_char(f.cohort, 'YYYY-MM') AS cohort_month,
       count(DISTINCT f.customer_id) AS customers,
       count(DISTINCT a.customer_id)
           FILTER (WHERE a.m = f.cohort + INTERVAL '1 month')
           AS active_next_month
FROM firsts f
LEFT JOIN act a ON a.customer_id = f.customer_id
GROUP BY 1
ORDER BY 1;
