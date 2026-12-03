"""Download the UCI Online Retail II dataset and convert it to bronze CSV.

Source: Chen, D. (2012). Online Retail II [Dataset]. UCI Machine
Learning Repository. https://doi.org/10.24432/C5CG6D
Licensed under CC BY 4.0. The raw data is NOT committed to this repo;
it lands in gitignored data/real/ and anyone can re-download it.

The workbook has two sheets ("Year 2009-2010", "Year 2010-2011") whose
date ranges overlap in early December 2010, so exact duplicate rows
exist across sheets. Bronze keeps every row plus source_sheet and
row_number metadata; deduplication happens in silver with a quarantine
reason, never silently here.
"""
import argparse
import csv
import hashlib
import json
import sys
import urllib.request
import zipfile
from datetime import datetime
from pathlib import Path

DATASET_URL = "https://archive.ics.uci.edu/static/public/502/online+retail+ii.zip"
EXPECTED_HEADERS = (
    "Invoice", "StockCode", "Description", "Quantity",
    "InvoiceDate", "Price", "Customer ID", "Country",
)
CSV_COLUMNS = (
    "invoice", "stock_code", "description", "quantity", "invoice_date",
    "price", "customer_id", "country", "source_sheet", "row_number",
)
# Non-merchandise stock codes enumerated from the data itself: postage,
# carriage, manual entries, discounts, samples, bank/Amazon fees,
# adjustments, bad-debt, test products and gift vouchers. Silver
# quarantines these with reason non_product_stock_code.
NON_PRODUCT_STOCK_CODES = frozenset({
    "POST", "DOT", "M", "m", "C2", "C3", "D", "S", "BANK CHARGES",
    "ADJUST", "ADJUST2", "AMAZONFEE", "CRUK", "B", "TEST001", "TEST002",
    "GIFT",
})


def is_non_product(stock_code):
    code = (stock_code or "").strip()
    return code in NON_PRODUCT_STOCK_CODES or code.startswith("gift_")


def is_cancellation(invoice):
    return bool(invoice) and str(invoice).strip().upper().startswith("C")


def normalize_value(value):
    """Excel cell -> bronze CSV text. Bronze stays raw but typed cells
    (dates, integral floats) get one canonical text form."""
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def row_to_record(row, source_sheet, row_number):
    values = [normalize_value(v) for v in row]
    values += [""] * (len(EXPECTED_HEADERS) - len(values))
    return dict(zip(CSV_COLUMNS, values[:8] + [source_sheet, str(row_number)], strict=True))


def classify_reject(record, seen_keys=None):
    """Mirror of the silver rules in sql/real/02_load_silver_real.sql.

    Returns the quarantine reason, or None if the row loads to silver.
    Missing customer_id is NOT a reject: it maps to the Unknown/Guest
    dimension member (key -1) so its revenue is not lost.
    """
    if not record["invoice"] or not record["stock_code"]:
        return "missing_key"
    try:
        quantity = int(record["quantity"])
        price = float(record["price"])
        datetime.strptime(record["invoice_date"], "%Y-%m-%d %H:%M:%S")
    except (ValueError, TypeError):
        return "invalid_typed_value"
    if seen_keys is not None:
        key = tuple(record[c] for c in CSV_COLUMNS[:8])
        if key in seen_keys:
            return "duplicate_exact_row"
        seen_keys.add(key)
    if is_non_product(record["stock_code"]):
        return "non_product_stock_code"
    if price < 0:
        return "negative_price"
    if quantity < 0 and not is_cancellation(record["invoice"]):
        return "negative_quantity_non_cancellation"
    if quantity == 0:
        return "zero_quantity"
    return None


def sha256_of(path):
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def download_zip(dest):
    print(f"Downloading {DATASET_URL}")
    try:
        urllib.request.urlretrieve(DATASET_URL, dest)
    except Exception as exc:  # network errors must be loud and clear
        raise SystemExit(f"Download failed: {exc}") from exc
    if dest.stat().st_size < 1_000_000:
        raise SystemExit(f"Downloaded file suspiciously small: {dest.stat().st_size} bytes")


def convert_workbook(xlsx_path, csv_path):
    try:
        import openpyxl
    except ImportError as exc:
        raise SystemExit(
            "openpyxl is required: pip install -r requirements-dev.txt") from exc
    wb = openpyxl.load_workbook(xlsx_path, read_only=True, data_only=True)
    counts = {}
    with open(csv_path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        for ws in wb.worksheets:
            rows = ws.iter_rows(values_only=True)
            header = tuple(normalize_value(v) for v in next(rows))
            if header != EXPECTED_HEADERS:
                raise SystemExit(f"Unexpected header in sheet {ws.title!r}: {header}")
            counts[ws.title] = 0
            for row_number, row in enumerate(rows, start=2):
                writer.writerow(row_to_record(row, ws.title, row_number))
                counts[ws.title] += 1
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--force", action="store_true", help="re-download and reconvert")
    parser.add_argument("--data-dir", default="data/real")
    args = parser.parse_args()
    data_dir = Path(args.data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    zip_path = data_dir / "online_retail_ii.zip"
    csv_path = data_dir / "bronze_invoice_lines.csv"
    manifest_path = data_dir / "manifest.json"
    if csv_path.exists() and manifest_path.exists() and not args.force:
        print(f"Already downloaded: {csv_path} (use --force to redo)")
        return
    if not zip_path.exists() or args.force:
        download_zip(zip_path)
    with zipfile.ZipFile(zip_path) as zf:
        names = [n for n in zf.namelist() if n.lower().endswith(".xlsx")]
        if len(names) != 1:
            raise SystemExit(f"Expected one .xlsx in zip, found {names}")
        zf.extract(names[0], data_dir)
        xlsx_path = data_dir / names[0]
    counts = convert_workbook(xlsx_path, csv_path)
    manifest = {
        "source": "UCI Online Retail II, Chen, D. (2012), DOI 10.24432/C5CG6D, CC BY 4.0",
        "url": DATASET_URL,
        "zip_sha256": sha256_of(zip_path),
        "zip_bytes": zip_path.stat().st_size,
        "sheet_rows": counts,
        "total_rows": sum(counts.values()),
    }
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    sys.exit(main())
