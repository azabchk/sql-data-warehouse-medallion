-- Monthly net revenue (GBP, cancellations netted). Sum over all
-- months reconciles to gold net revenue in docs/real_data.md.
SELECT to_char(date_trunc('month', invoice_date), 'YYYY-MM') AS month,
       round(sum(line_amount), 2) AS net_revenue_gbp,
       count(*) AS lines
FROM gold.fact_invoice_lines
GROUP BY 1
ORDER BY 1;
