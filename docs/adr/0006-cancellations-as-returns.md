# ADR 0006: Cancellations are flagged returns, not deleted sales

Status: accepted (real-data mode). Invoices prefixed `C` load to
silver with `is_cancellation`, appear in `gold.fact_returns` with
negative amounts, and net against `gold.fact_sales`. Deleting them
would overstate revenue by £716,462.57. They cannot be matched to
their original invoice (source has no reference), so netting is
aggregate, documented as a limitation.
