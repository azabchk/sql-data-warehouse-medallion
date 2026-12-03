# Analytics layer

Six business questions answered in SQL against the gold star schema
(`sql/analytics/`). Results below are from the actual demo run
(synthetic data, 5,000 order lines, revenue 32,506,939.38). Reproduce
with `psql -f sql/analytics/<file>.sql` against the loaded warehouse.

## 1. Monthly revenue trend (`01_monthly_revenue.sql`)

33 months (2023-01 to 2025-09). First months:

| Month | Order lines | Units | Revenue |
|---|---:|---:|---:|
| 2023-01 | 172 | 542 | 1,185,722.00 |
| 2023-02 | 127 | 406 | 898,083.49 |
| 2023-03 | 150 | 444 | 929,452.06 |
| 2023-04 | 149 | 473 | 964,982.00 |
| 2023-05 | 158 | 477 | 1,031,238.32 |
| 2023-06 | 157 | 458 | 915,035.23 |

30 rows with unparseable order dates are excluded here (nulled in
silver, counted by the defect report). Chart:
[assets/monthly_revenue.svg](assets/monthly_revenue.svg), generated from
gold by `scripts/generate_chart.py`.

## 2. Top products (`02_top_products.sql`)

| Product | Category | Order lines | Units | Revenue |
|---|---|---:|---:|---:|
| Carbon Helmet 81 | Accessories | 58 | 184 | 700,475.12 |
| Echo Brake 78 | Components | 54 | 179 | 610,637.02 |
| Carbon Short 92 | Clothing | 52 | 162 | 556,813.44 |
| Nomad Road Bike 49 | Bikes | 43 | 158 | 520,022.24 |
| Nomad Lock 71 | Accessories | 37 | 135 | 517,085.10 |

## 3. Sales by country (`03_sales_by_country.sql`)

| Country | Customers | Order lines | Revenue | Share % |
|---|---:|---:|---:|---:|
| United States | 202 | 1,008 | 6,606,920.56 | 20.32 |
| Germany | 170 | 823 | 5,438,282.63 | 16.73 |
| France | 159 | 783 | 4,983,070.77 | 15.33 |
| Uzbekistan | 141 | 727 | 4,772,783.85 | 14.68 |
| United Kingdom | 137 | 697 | 4,640,600.25 | 14.28 |
| Egypt | 132 | 690 | 4,296,335.97 | 13.22 |
| Unknown | 48 | 272 | 1,768,945.35 | 5.44 |

## 4. Repeat-customer rate (`04_repeat_customer_rate.sql`)

989 buying customers, 956 repeat (96.66%), 5.06 orders per customer on
average. (Synthetic uniform-random assignment inflates repeat rate;
the query is the point, not the business insight.)

## 5. Category revenue share (`05_category_revenue_share.sql`)

Top subcategories: Brakes 9.73%, Locks 9.70%, Jerseys 9.25%,
Touring Bikes 9.04%, Shorts 8.76% — revenue is evenly spread across
the 12 subcategories (6.68–9.73% each).

## 6. Average order value (`06_average_order_value.sql`)

| Segment | Orders | Revenue | Avg order value |
|---|---:|---:|---:|
| Married | 1,939 | 12,822,370.98 | 6,612.88 |
| Unknown | 1,060 | 6,970,437.34 | 6,575.88 |
| **ALL** | **5,000** | **32,506,939.38** | **6,501.39** |
| Single | 2,001 | 12,714,131.06 | 6,353.89 |
