"""Independent net-revenue verification for the UCI real-data mode.

Recomputes net revenue from the raw bronze CSV with only the Python
standard library (csv + Decimal) -- no warehouse, no SQL, no pandas --
applying the documented silver rules in priority order. This is a
second, independent implementation of the money path: if it agrees
with the warehouse gold total, the revenue number does not depend on
one code path being right.

Rules (docs/real_data.md): quarantine missing keys, invalid typed
values, exact duplicate rows (first copy kept), non-product stock
codes, negative prices, negative-quantity non-cancellations and
zero-quantity rows. Keep cancellations (netted), missing Customer ID
(Unknown/Guest), zero-price lines. Net = sum(quantity * price) over
kept rows, in Decimal arithmetic.
"""
import csv
import sys
from collections import Counter
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path

CSV_PATH = Path("data/real/bronze_invoice_lines.csv")
EXPECTED_NET = Decimal("18927399.05")
NON_PRODUCT = frozenset({
    "POST", "DOT", "M", "m", "C2", "C3", "D", "S", "BANK CHARGES",
    "ADJUST", "ADJUST2", "AMAZONFEE", "CRUK", "B", "TEST001",
    "TEST002", "GIFT",
})
KEY_COLUMNS = ("invoice", "stock_code", "description", "quantity",
               "invoice_date", "price", "customer_id", "country")


def classify(row, seen):
    if not row["invoice"] or not row["stock_code"]:
        return "missing_key"
    try:
        quantity = int(row["quantity"])
        price = Decimal(row["price"])
    except (ValueError, InvalidOperation):
        return "invalid_typed_value"
    key = tuple(row[c] for c in KEY_COLUMNS)
    if key in seen:
        return "duplicate_exact_row"
    seen.add(key)
    code = row["stock_code"].strip()
    if code in NON_PRODUCT or code.startswith("gift_"):
        return "non_product_stock_code"
    if price < 0:
        return "negative_price"
    if quantity < 0 and not row["invoice"].startswith("C"):
        return "negative_quantity_non_cancellation"
    if quantity == 0:
        return "zero_quantity"
    return None


def main():
    if not CSV_PATH.exists():
        raise SystemExit(f"{CSV_PATH} missing; run make real-download first")
    seen = set()
    reasons = Counter()
    reason_value = Counter()
    kept = 0
    net = Decimal("0")
    net_rounded = Decimal("0")  # warehouse stores price NUMERIC(12,2)
    raw_total = Decimal("0")
    with open(CSV_PATH, newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            try:
                value = int(row["quantity"]) * Decimal(row["price"])
            except (ValueError, InvalidOperation):
                value = Decimal("0")
            raw_total += value
            reason = classify(row, seen)
            if reason:
                reasons[reason] += 1
                reason_value[reason] += value
            else:
                kept += 1
                net += value
                price2 = Decimal(row["price"]).quantize(
                    Decimal("0.01"), rounding=ROUND_HALF_UP)
                net_rounded += int(row["quantity"]) * price2
    print(f"bronze rows read      : {kept + sum(reasons.values()):,}")
    print(f"kept (silver) rows    : {kept:,}")
    for reason, count in sorted(reasons.items()):
        print(f"quarantine {reason:<38} {count:>8,}  "
              f"value GBP {reason_value[reason]:>14,.2f}")
    print(f"raw bronze total GBP  : {raw_total:,.2f}")
    print(f"independent net GBP   : {net:,.2f} (exact Decimal)")
    print(f"price rounded to 2dp  : {net_rounded:,.2f} (warehouse NUMERIC(12,2))")
    print(f"warehouse gold GBP    : {EXPECTED_NET:,.2f}")
    diff = net_rounded - EXPECTED_NET
    print(f"difference GBP        : {diff:,.2f}")
    if diff != 0:
        print("MISMATCH", file=sys.stderr)
        return 1
    print("MATCH: agrees to the penny under warehouse 2dp price rounding; "
          "exact-Decimal total differs by the sub-penny prices (18 rows at GBP 0.001)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
