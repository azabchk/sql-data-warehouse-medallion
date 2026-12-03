# ADR 0008: Exact duplicates — sheet overlap vs within-sheet repeats

Status: accepted (v2.1.2, split measured from the bronze CSV).

Silver quarantines every exact repeat of the eight source fields
(invoice, stock code, description, quantity, invoice date, price,
customer id, country), keeping the first copy
(`duplicate_exact_row`). That is 34,335 rows worth £431,716.87 — but
the two populations inside it are not equally certain, so they are
measured separately (first occurrence's `source_sheet` vs the
duplicate's):

| Population | Rows | Value (GBP) |
|---|---:|---:|
| Cross-sheet (Excel sheet overlap) | 22,523 | +377,488.45 |
| Within-sheet repeats | 11,812 | +54,228.42 |
| — of which "Year 2009-2010" | 6,865 | |
| — of which "Year 2010-2011" | 4,947 | |
| **Total `duplicate_exact_row`** | **34,335** | **+431,716.87** |

All 22,523 cross-sheet duplicates run "Year 2009-2010" →
"Year 2010-2011": the workbook publishes December 2010 in both
sheets, so these are the same lines twice — dropping them is not a
judgement call.

The 11,812 within-sheet repeats are the judgement call. A genuine
repeat line on one invoice is conceivable, but an exact repeat of
every field including the timestamp to the second is far more likely
a source-system double-post, and the source has no line id to tell
the two apart. Decision: quarantine them like the overlap, with the
sensitivity stated instead of hidden — keeping them (all other
silver rules still applied; 12 of them are non-product codes and
would quarantine anyway) would load 11,800 more rows worth
£53,862.45 and put net revenue at £18,981,261.50 instead of
£18,927,399.05 (+0.28%). Anyone who prefers the other convention can
flip one rule and land exactly on that number.
