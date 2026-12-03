# Scale benchmark

Measured 2026-12-03 by `scripts/benchmark_scale.py` against a scratch database (`warehouse_bench`) using the exact SQL in `sql/`. The default demo dataset and database are not touched.

## Environment

- PostgreSQL: PostgreSQL 16.16 (Debian 16.16-1.pgdg13+1) on x86_64-pc-linux-gnu, compiled by gcc (Debian 14.2.0-19) 14.2.0, 64-bit
- Host: Linux x86_64, developer laptop, Docker Compose `postgres:16` container
- Dataset: 1,000,000 generated sales rows (+1,000 duplicate lines, 1,000 orphan-customer rows), 50,000 customers, 500 products, seed 7, synthetic
- CSV generation: 18.1s (not part of pipeline timing)

## Pipeline load time by layer

| Layer | Seconds |
|---|---:|
| init | 0.74 |
| bronze | 6.32 |
| silver | 72.76 |
| gold | 1.73 |
| observability | 0.30 |
| **total** | **81.85** |

## Row counts after load

| Table | Rows |
|---|---:|
| bronze.crm_sales | 1,001,000 |
| silver.crm_sales | 999,000 |
| gold.fact_sales | 999,000 |
| quarantine.rejected_rows | 2,000 |

## Query time before / after indexes

Median of 3 `EXPLAIN ANALYZE` runs, milliseconds. Indexes added: `silver.crm_sales (customer_id, order_date)`, `(order_date)`, `(product_key)`. Gold is views over silver, so silver indexes serve gold queries too.

| Query | Before (ms) | After (ms) |
|---|---:|---:|
| monthly_revenue | 1465.8 | 468.2 |
| top_products | 1037.3 | 1051.3 |
| customer_history_lookup | 67.0 | 0.0 |
| country_revenue | 1372.9 | 1380.9 |

Full-table aggregations (monthly revenue, country revenue) stay sequential-scan bound, as expected; the selective customer history lookup is where the composite index pays off:

```
Sort (actual time=0.030..0.031 rows=6 loops=1)
  Sort Key: order_date
  Sort Method: quicksort  Memory: 25kB
  ->  Bitmap Heap Scan on crm_sales (actual time=0.018..0.025 rows=6 loops=1)
        Recheck Cond: ((customer_id = 25000) AND (order_date >= '2024-01-01'::date) AND (order_date <= '2024-12-31'::date))
        Heap Blocks: exact=6
        ->  Bitmap Index Scan on idx_bench_sales_customer_date (actual time=0.012..0.012 rows=6 loops=1)
              Index Cond: ((customer_id = 25000) AND (order_date >= '2024-01-01'::date) AND (order_date <= '2024-12-31'::date))
Planning Time: 0.098 ms
Execution Time: 0.049 ms
```

## Partitioning decision

Monthly range partitioning of the fact/sales table was evaluated and
**not adopted at this scale**: gold is views over silver, and at
~999,000 silver sales rows the indexed monthly aggregation already
runs in 468 ms and selective lookups in 0.04 ms. Partitioning would
add DDL/maintenance complexity (partition creation, unique-key
restrictions on the silver PK, backfill routing) for pruning gains
that only matter when queries filter to a small date range over a
much larger table. Revisit when silver sales exceeds ~50M rows, when
retention/archival by month is required, or when month-filtered
queries dominate and measure slow despite the order_date index.
See docs/adr/0003-partitioning-decision.md.

Reproduce: `python3 scripts/benchmark_scale.py` (needs the Docker warehouse running; ~1M rows by default).
