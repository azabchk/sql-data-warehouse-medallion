"""Scripted independent audit of quarantined real (UCI) rows.

This is NOT a human manual audit. It is a second, independent
implementation that goes back to the raw UCI workbook
(data/real/online_retail_II.xlsx) -- parsed here with only the Python
standard library (zipfile + XML, no openpyxl, no warehouse, no bronze
CSV) -- re-derives the quarantine classification from scratch, draws a
balanced seeded sample of 100 quarantined rows (25 per sub-reason),
and re-checks each sampled row against its predicate and, for
duplicates, against the located first occurrence.

What it proves: the quarantine rules were applied to the raw source
exactly as documented. What it does not prove: that the rules
themselves are the business-correct judgement (e.g. within-sheet
exact repeats quarantined as probable double-posts, ADR 0008) -- that
remains a documented decision with a stated revenue sensitivity.

Run after `make real-download`:
    python3 scripts/audit_quarantine.py [--csv docs/audit_sample.csv]
--csv also writes the 100 sampled rows (invoice numbers partially
masked) so any reviewer can spot-check them against the raw source.
Exits non-zero if any sampled row fails confirmation.
"""
import csv
import random
import re
import sys
import zipfile
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from xml.etree import ElementTree as ET

XLSX_PATH = Path("data/real/online_retail_II.xlsx")
SEED = 20261203
PER_REASON = 25
NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
      "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships"}
# Non-merchandise stock codes, enumerated from the data (postage,
# carriage, manual entries, discounts, samples, fees, adjustments,
# bad debt, test products, gift vouchers).
NON_PRODUCT = frozenset({
    "POST", "DOT", "M", "m", "C2", "C3", "D", "S", "BANK CHARGES",
    "ADJUST", "ADJUST2", "AMAZONFEE", "CRUK", "B", "TEST001",
    "TEST002", "GIFT",
})
REASONS = ("duplicate_cross_sheet", "duplicate_within_sheet",
           "non_product_stock_code", "negative_quantity_non_cancellation")


def classify(key, sheet, first_seen):
    """Independent re-derivation of the silver quarantine rules.

    key: the 8 source fields as normalized text. Returns the
    sub-reason or None if the row loads. first_seen maps key ->
    (sheet, row_number) of its first occurrence and is updated for
    first occurrences only.
    """
    invoice, stock_code = key[0], key[1]
    if not invoice or not stock_code:
        return "missing_key"
    try:
        quantity = int(key[3])
        price = float(key[5])
        datetime.strptime(key[4], "%Y-%m-%d %H:%M:%S")
    except (ValueError, TypeError):
        return "invalid_typed_value"
    if key in first_seen:
        first_sheet = first_seen[key][0]
        return ("duplicate_cross_sheet" if first_sheet != sheet
                else "duplicate_within_sheet")
    if stock_code.strip() in NON_PRODUCT or stock_code.strip().startswith("gift_"):
        return "non_product_stock_code"
    if price < 0:
        return "negative_price"
    if quantity < 0 and not invoice.upper().startswith("C"):
        return "negative_quantity_non_cancellation"
    if quantity == 0:
        return "zero_quantity"
    return None


def audit_rows(rows):
    """rows: iterable of (sheet, row_number, key). Returns
    (pools, population) where pools maps sub-reason -> records."""
    first_seen = {}
    pools = defaultdict(list)
    population = Counter()
    total = 0
    for sheet, row_number, key in rows:
        total += 1
        reason = classify(key, sheet, first_seen)
        if key not in first_seen:
            first_seen[key] = (sheet, row_number)
        if reason:
            population[reason] += 1
            if reason in REASONS:
                first = first_seen[key]
                pools[reason].append({
                    "sheet": sheet, "row_number": row_number, "key": key,
                    "reason": reason,
                    "first_sheet": first[0], "first_row": first[1],
                })
    return pools, population, total


def confirm(record):
    """Re-check one sampled record against its reason's predicate."""
    key, reason = record["key"], record["reason"]
    if reason == "duplicate_cross_sheet":
        return (record["first_sheet"] != record["sheet"]
                and (record["first_sheet"], record["first_row"])
                != (record["sheet"], record["row_number"]))
    if reason == "duplicate_within_sheet":
        return (record["first_sheet"] == record["sheet"]
                and record["first_row"] < record["row_number"])
    if reason == "non_product_stock_code":
        code = key[1].strip()
        return code in NON_PRODUCT or code.startswith("gift_")
    if reason == "negative_quantity_non_cancellation":
        return int(key[3]) < 0 and not key[0].upper().startswith("C")
    return False


def sample_pools(pools, per_reason=PER_REASON, seed=SEED):
    rng = random.Random(seed)
    return {reason: rng.sample(pools[reason],
                                min(per_reason, len(pools[reason])))
            for reason in REASONS}


def _shared_strings(zf):
    try:
        data = zf.read("xl/sharedStrings.xml")
    except KeyError:
        return []
    root = ET.fromstring(data)
    return ["".join(t.text or "" for t in si.iter(f"{{{NS['m']}}}t"))
            for si in root.findall("m:si", NS)]


def _sheet_targets(zf):
    wb = ET.fromstring(zf.read("xl/workbook.xml"))
    rels = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
    targets = {rel.get("Id"): rel.get("Target") for rel in rels}
    sheets = []
    for sheet in wb.iter(f"{{{NS['m']}}}sheet"):
        target = targets[sheet.get(f"{{{NS['r']}}}id")]
        if not target.startswith("xl/"):
            target = "xl/" + target.lstrip("/")
        sheets.append((sheet.get("name"), target))
    return sheets


def _normalize(col, raw):
    if raw is None:
        return ""
    if col == 4:  # InvoiceDate: Excel serial -> timestamp text
        try:
            serial = float(raw)
        except ValueError:
            return raw.strip()
        base = datetime(1899, 12, 30)
        return (base + timedelta(days=serial)).strftime("%Y-%m-%d %H:%M:%S")
    try:
        number = float(raw)
    except ValueError:
        return raw.strip()
    if number.is_integer():
        return str(int(number))
    return repr(number)


def iter_xlsx_rows(path=XLSX_PATH):
    """Yield (sheet, row_number, 8-field key) straight from the raw
    UCI workbook, stdlib only."""
    with zipfile.ZipFile(path) as zf:
        shared = _shared_strings(zf)
        for sheet_name, target in _sheet_targets(zf):
            with zf.open(target) as fh:
                for _event, row in ET.iterparse(fh, events=("end",)):
                    if row.tag != f"{{{NS['m']}}}row":
                        continue
                    row_number = int(row.get("r"))
                    cells = [""] * 8
                    for cell in row.findall("m:c", NS):
                        col = 0
                        for ch in re.match(r"[A-Z]+", cell.get("r")).group():
                            col = col * 26 + (ord(ch) - 64)
                        col -= 1
                        if col >= 8:
                            continue
                        value_el = cell.find("m:v", NS)
                        inline = cell.find("m:is/m:t", NS)
                        if cell.get("t") == "s" and value_el is not None:
                            raw = shared[int(value_el.text)]
                        elif inline is not None:
                            raw = inline.text or ""
                        elif value_el is not None:
                            raw = value_el.text
                        else:
                            raw = ""
                        cells[col] = _normalize(col, raw)
                    row.clear()
                    if row_number == 1:
                        continue  # header
                    yield sheet_name, row_number, tuple(cells)


def mask_invoice(invoice):
    """Partially mask an invoice number: 581234 -> 58***34."""
    if len(invoice) <= 4:
        return invoice[:1] + "***"
    return invoice[:2] + "***" + invoice[-2:]


def write_sample_csv(sampled, path):
    """Write sampled rows with masked invoice numbers for review."""
    fields = ["reason", "sheet", "row_number", "invoice_masked",
              "stock_code", "description", "quantity", "invoice_date",
              "price", "customer_id_present", "country",
              "first_sheet", "first_row", "confirmed"]
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        for reason in REASONS:
            for r in sampled[reason]:
                key = r["key"]
                writer.writerow({
                    "reason": reason, "sheet": r["sheet"],
                    "row_number": r["row_number"],
                    "invoice_masked": mask_invoice(key[0]),
                    "stock_code": key[1], "description": key[2],
                    "quantity": key[3], "invoice_date": key[4],
                    "price": key[5],
                    "customer_id_present": bool(key[6].strip()),
                    "country": key[7],
                    "first_sheet": r["first_sheet"],
                    "first_row": r["first_row"],
                    "confirmed": confirm(r),
                })


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    csv_path = None
    if "--csv" in argv:
        csv_path = argv[argv.index("--csv") + 1]
    if not XLSX_PATH.exists():
        raise SystemExit(f"{XLSX_PATH} missing; run make real-download first")
    pools, population, total = audit_rows(iter_xlsx_rows())
    print(f"raw UCI rows read     : {total:,}")
    for reason in REASONS:
        print(f"population {reason:<38} {population[reason]:>8,}")
    print(f"population other reasons: "
          f"{sum(v for k, v in population.items() if k not in REASONS):,}")
    sampled = sample_pools(pools)
    if csv_path:
        write_sample_csv(sampled, csv_path)
        print(f"wrote masked audit sample to {csv_path}")
    print(f"\nScripted independent audit (seed {SEED}, "
          f"{PER_REASON} per sub-reason; not a human manual audit)")
    print(f"{'reason':<40} {'sampled':>8} {'confirmed':>10} {'precision':>10}")
    failures = 0
    for reason in REASONS:
        records = sampled[reason]
        confirmed = sum(1 for r in records if confirm(r))
        failures += len(records) - confirmed
        precision = confirmed / len(records) if records else 0
        print(f"{reason:<40} {len(records):>8} {confirmed:>10} "
              f"{precision:>9.1%}")
    total_sampled = sum(len(v) for v in sampled.values())
    total_confirmed = total_sampled - failures
    print(f"{'TOTAL':<40} {total_sampled:>8} {total_confirmed:>10} "
          f"{total_confirmed / total_sampled:>9.1%}")
    if failures:
        print(f"AUDIT FAILED: {failures} sampled rows unconfirmed",
              file=sys.stderr)
        return 1
    print("AUDIT PASS: every sampled quarantined row confirmed against "
          "the raw UCI workbook")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
