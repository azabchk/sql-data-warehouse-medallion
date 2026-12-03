# Interview guide — 5-minute walkthrough + Q&A

## Walkthrough (5 minutes)
1. Problem: CRM and ERP numbers disagree; nobody trusts the report.
2. Bronze: raw TEXT, everything kept, ingest metadata
   (source_sheet/batch_id/ingested_at/row_number on real data).
3. Silver: typed, deduped, standardized; every reject quarantined
   with a reason — nothing silently dropped.
4. Gold: star schema, surrogate keys, SCD2 customer history,
   fact_sales vs fact_returns on real data.
5. Proof: 414/414 known defects, blind holdout (89.2% before fix →
   537/537 fresh seed after closing five gaps), 25 quality checks,
   reconciliation bronze→gold, CI gates.
6. Real data: 1,067,371 UCI lines, sheet overlap deduplicated,
   Unknown/Guest member, £18,927,399.05 net revenue reconciled.

## Q&A
1. Why quarantine instead of delete? Row accounting + replay + impact
   measurement (ADR 0004).
2. Why PostgreSQL not SQL Server/dbt? ADR 0001/0002; SQL depth first.
3. What if the pipeline dies mid-run? Loads are transactional;
   watermark advances only with its batch; rerun is idempotent
   (tested).
4. How do you know gold matches source? Reconciliation checks +
   row-accounting invariant asserted every run.
5. Missing customer ids? Unknown/Guest member -1 (ADR 0005).
6. Cancellations? Flagged returns, netted, not deleted (ADR 0006).
7. Schema drift? YAML contracts validated before bronze; drift fails
   naming the column and contract.
8. Scale? 1M-row benchmark with EXPLAIN ANALYZE; partitioning
   evaluated and rejected with numbers (ADR 0003).
9. SCD2 why customers? Attributes change (city/country); history
   table with hash change detection, tested twice-change.
10. What is NOT production here? Synthetic demo + one real dataset,
    local Docker, no secrets manager, no real alerting webhook —
    see README limitations and cloud mapping.
