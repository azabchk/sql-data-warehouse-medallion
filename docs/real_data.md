# Real data mode (v2.1) — UCI Online Retail II

The synthetic demo proves the warehouse mechanics against known,
injected defects. This mode runs the same medallion patterns against a
real, messy source. There is **no ground truth** on real data, so no
recall/precision claim is made here — only issues found, by type, with
row counts and monetary impact.

## Source and license

- **Dataset:** Online Retail II — all transactions of a UK-based,
  non-store online retailer (gift-ware, many wholesale customers),
  2009-12-01 to 2011-12-09.
- **Citation:** Chen, D. (2012). *Online Retail II* [Dataset]. UCI
  Machine Learning Repository. https://doi.org/10.24432/C5CG6D
- **License:** Creative Commons Attribution 4.0 International
  (CC BY 4.0). Attribution is given here and in the README.
- **Download:** `scripts/download_real_data.py` fetches the zip from
  UCI (no account needed), records its SHA-256 in
  `data/real/manifest.json`, and converts both Excel sheets to one
  bronze CSV. Raw data is gitignored (`data/real/`), never committed.
  Observed zip: 45,622,418 bytes, SHA-256
  `572e36277c2390fbfde10664750731e0a86f55e33470d91919085f0408e67bfb`.

Run it (separate database `warehouse_real`, separate make targets —
the synthetic demo and its numbers are untouched):

```bash
make real-download   # once, ~46 MB from UCI
make real-run        # bronze -> silver (2 incremental batches) -> gold
```

## Mapping

| Source column | Bronze | Silver | Gold |
|---|---|---|---|
| Invoice | `invoice` TEXT | `invoice`, `is_cancellation` (`C` prefix) | fact `invoice` |
| StockCode | `stock_code` TEXT | `stock_code` | `dim_products.stock_code` |
| Description | `description` TEXT | `description` (NULL if empty) | canonical = most frequent variant; `description_variants` counts the rest |
| Quantity | `quantity` TEXT | `quantity` INTEGER | fact `quantity` |
| InvoiceDate | `invoice_date` TEXT | `invoice_date` TIMESTAMP | fact `invoice_date` |
| Price | `price` TEXT | `price` NUMERIC (GBP) | fact `price`, `line_amount = quantity * price` |
| Customer ID | `customer_id` TEXT | `customer_id` INTEGER, NULL if missing | `dim_customers`, missing → Unknown/Guest key **-1** |
| Country | `country` TEXT | `country` | fact + customer modal country |
| (ingest) | `source_sheet`, `batch_id`, `ingested_at`, `row_number` | `source_sheet`, `source_row_number` | — |

Gold: `dim_customers` (plus Unknown/Guest member), `dim_products`,
`fact_invoice_lines` (all lines, flagged), split into `fact_sales`
(non-cancellation) and `fact_returns` (cancellations, negative
amounts). Net revenue = fact_sales + fact_returns.

## Sheet overlap — checked before merging

The workbook's two sheets overlap: "Year 2009-2010" runs to
2010-12-09 and "Year 2010-2011" starts 2010-12-01. Concatenating
naively double-counts that period. Bronze keeps every row with its
`source_sheet`; silver quarantines exact duplicates
(`duplicate_exact_row`, first copy kept). Silver also loads
incrementally by invoice-date watermark — batch 1 before 2010-12-01,
batch 2 from 2010-12-01 — so the whole overlap falls inside one batch
where deduplication sees both copies.

## Cleaning decisions, with impact

One reason per quarantined row, in priority order. Values are
`quantity * price` in GBP, i.e. what the row would have done to
revenue if loaded as-is.

| Decision | Rows | Value (GBP) |
|---|---:|---:|
| Quarantine `duplicate_exact_row` — cross-sheet (sheet overlap) | 22,523 | +377,488.45 |
| Quarantine `duplicate_exact_row` — within-sheet repeats | 11,812 | +54,228.42 |
| Quarantine `non_product_stock_code` (POST/DOT postage, M manual, C2 carriage, D discount, S samples, BANK CHARGES, AMAZONFEE, ADJUST, CRUK, B bad debt, TEST001/2, gift vouchers — enumerated from the data) | 5,801 | −71,865.37 |
| Quarantine `negative_quantity_non_cancellation` (stock adjustments; all priced 0) | 3,391 | 0.00 |
| Keep cancellations as flagged returns (`fact_returns`) | 17,915 | −716,462.57 |
| Keep missing Customer ID as Unknown/Guest (key −1) instead of quarantining | 229,600 | +2,568,806.36 net kept |
| Keep zero-price lines, flagged `is_zero_price` | 2,572 | 0.00 |
| Keep missing description (product name unknown) | 1,608 | — |

Duplicate split ([ADR 0008](adr/0008-exact-duplicates.md)): all
22,523 cross-sheet duplicates are the December-2010 sheet overlap
("Year 2009-2010" → "Year 2010-2011") — the same lines published
twice. The 11,812 within-sheet repeats (6,865 + 4,947 by sheet) are
quarantined as probable double-posts; keeping them (other rules
still applied) would add £53,862.45 for a net of £18,981,261.50
(+0.28%).

Before/after: bronze raw line value **£19,287,250.57** → gold net
revenue **£18,927,399.05**. The £359,851.52 difference is exactly the
quarantined value above (rounding aside) — reconciliation is asserted
in the runner (`bronze = silver + quarantine`,
`silver = fact_sales + fact_returns`) and fails the run otherwise.

## Real results (full dataset, actual run)

| Metric | Value |
|---|---:|
| Bronze rows (525,461 + 541,910 by sheet) | 1,067,371 |
| Silver rows | 1,023,844 |
| Quarantined rows | 43,527 |
| Gold customers (excl. Unknown/Guest) | 5,876 |
| Gold products | 4,972 |
| Fact sales / returns rows | 1,005,929 / 17,915 |
| Distinct invoices / countries | 48,764 / 43 |
| Gross revenue (GBP) | £19,643,861.62 |
| Returns (GBP) | −£716,462.57 |
| **Net revenue (GBP, cancellations netted)** | **£18,927,399.05** |
| Date range | 2009-12-01 07:45 → 2011-12-09 12:50 |
| Incremental batches | 502,938 read → 491,479 loaded; then 564,433 read → 532,365 loaded |
| Pipeline runtime (COPY + silver + gold + stats) | ~27 s |

Products with more than one description variant: 752 (max 6 variants
for one StockCode) — canonical name is the most frequent, variants are
counted, not hidden.

## Real analytics (reconciled)

Queries in `sql/real/analytics/`. Monthly net revenue over 25 months
sums to exactly £18,927,399.05 (the gold net total); peak month
2011-11 at £1,427,124.54. Top product: 22423 REGENCY CAKESTAND 3
TIER, £330,590.32 gross. Repeat customers: 4,234 of 5,853 identified
customers ordered more than once (72.3%); average order value
£474.97. RFM-style segments: champions 1,040 customers /
£10,969,072.15 net; loyal 1,421 / £3,323,042.35; regular 1,983 /
£1,619,037.18; one-time 1,432 / £447,441.01. First cohort (2009-12,
951 customers): 333 active again next month.

SCD2-style example from the data itself: StockCode 20685 was sold as
"RED SPOTTY COIR DOORMAT" (2009-12 to 2010-03), "DOOR MAT RED SPOT"
(2010-02 to 2010-10), "DOORMAT RED SPOT" (2010-06 to 2010-11) and
"DOORMAT RED RETROSPOT" (2010-09 to 2011-12) — description drift over
time on one product, which is why dim_products keeps the modal name
plus a variant count instead of pretending one name is canonical.

## Independent revenue verification

`scripts/verify_real_revenue.py` recomputes net revenue from the raw
bronze CSV (`data/real/bronze_invoice_lines.csv`) outside the
warehouse — Python standard library only (`csv` + `Decimal`), no SQL,
no pandas — applying the documented silver rules in priority order
(missing key → invalid typed value → exact duplicate → non-product
code → negative price → negative-quantity non-cancellation → zero
quantity; cancellations and missing Customer ID kept).

Result (actual run, 2026-12-03):

| | Rows | GBP |
|---|---:|---:|
| Bronze read | 1,067,371 | 19,287,250.57 raw |
| Quarantine `duplicate_exact_row` — cross-sheet (sheet overlap) | 22,523 | +377,488.45 |
| Quarantine `duplicate_exact_row` — within-sheet repeats | 11,812 | +54,228.42 |
| Quarantine `non_product_stock_code` | 5,801 | −71,865.37 |
| Quarantine `negative_quantity_non_cancellation` | 3,391 | 0.00 |
| Kept (silver) | 1,023,844 | — |
| Independent net, exact Decimal | | **18,927,399.07** |
| Independent net, price rounded to 2dp | | **18,927,399.05** |
| Warehouse gold net | | **18,927,399.05** |

The £0.02 difference between the exact-Decimal total and the
warehouse is fully explained: 18 source rows are priced at £0.001
(sub-penny), and silver stores `price NUMERIC(12,2)`, rounding them
to £0.00. Under the warehouse's documented 2-decimal price semantics
the independent recomputation agrees **to the penny**. Row counts
also match exactly (bronze, silver, and every quarantine reason).

## Scripted independent audit of quarantine

Not a human manual audit — a scripted one, labelled as such.
`scripts/audit_quarantine.py` is a second, independent implementation:
it parses the raw UCI workbook (`online_retail_II.xlsx`) directly with
only the Python standard library (zipfile + XML; no openpyxl, no
warehouse, no bronze CSV), re-derives the quarantine classification
from scratch, draws a balanced seeded sample (seed 20261203) of 100
quarantined rows — 25 per sub-reason — and re-checks each sampled row
against its predicate and, for duplicates, against the located first
occurrence in the raw sheets.

Result (actual run, 2026-12-03; raw rows read 1,067,371, population
counts reproduced exactly, other reasons 0):

| Reason | Population | Sampled | Confirmed | Precision |
|---|---:|---:|---:|---:|
| `duplicate_cross_sheet` | 22,523 | 25 | 25 | 100% |
| `duplicate_within_sheet` | 11,812 | 25 | 25 | 100% |
| `non_product_stock_code` | 5,801 | 25 | 25 | 100% |
| `negative_quantity_non_cancellation` | 3,391 | 25 | 25 | 100% |
| **Total** | **43,527** | **100** | **100** | **100%** |

Scope, honestly: this proves the documented rules were applied to the
raw source exactly as written (rule-application precision). It does
not prove each rule is the business-correct judgement — e.g.
within-sheet exact repeats quarantined as probable double-posts
remains the ADR 0008 decision, with its +0.28% revenue sensitivity
stated. Runtime ~2m11s (stdlib XML parsing of the 46 MB workbook);
CI does not download the dataset, so the audit runs locally after
`make real-download` and its classifier/sampler are unit-tested in CI.

The 100 sampled rows themselves are published in
[audit_sample.csv](audit_sample.csv) (invoice numbers partially
masked, e.g. `58***34`), generated by
`python3 scripts/audit_quarantine.py --csv docs/audit_sample.csv`.
Sampling method: stratified by sub-reason — 25 rows drawn per reason
with `random.Random(20261203)` from each reason's full population —
so any reviewer can open the raw workbook at the listed sheet/row
and spot-check a row in minutes.

## Known limitations

- One retailer, 2009–2011: patterns (wholesale gift-ware, UK-heavy —
  941,434 of 1,023,844 silver rows are United Kingdom) do not
  generalize to other businesses or periods.
- ~22% of bronze lines have no Customer ID; customer-level analysis
  only covers identified customers, revenue is preserved via the
  Unknown/Guest member.
- Cancellations cannot be linked to their original invoice (the
  source gives no reference), so returns are netted in aggregate, not
  matched line-by-line.
- No ground truth: quarantine rules are documented judgement calls
  (e.g. gift vouchers treated as non-merchandise), not measured
  detection rates. The synthetic demo remains the measured part.
