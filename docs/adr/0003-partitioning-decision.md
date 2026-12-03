# ADR 0003: No monthly partitioning yet

## Context

Council review asked whether the fact table should be monthly
range-partitioned. Gold `fact_sales` is a view over `silver.crm_sales`,
so partitioning would apply to the silver sales table.

## Evidence

`docs/benchmarks.md` (1M-row benchmark): indexed monthly aggregation
runs in hundreds of milliseconds and selective customer lookups in
well under 1 ms at ~1M silver rows. Full-table aggregations are
sequential-scan bound either way; partitioning only helps queries
that prune to a few months.

## Decision

Do not partition now. Costs at this scale: partition DDL/maintenance,
the silver primary key would have to include the partition key,
backfill/incremental routing complexity, and more moving parts in CI.

## Revisit when

- silver sales exceeds ~50M rows, or
- retention/archival by month is required, or
- month-filtered queries dominate and measure slow despite the
  `(order_date)` index.
