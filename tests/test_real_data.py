"""Unit tests for the real-data mapper/cleaning rules (v2.1).

CI never downloads the 1M-row UCI dataset: these tests run the Python
mirror of the silver rules against a small committed fixture that
mimics the real columns, including a cancellation, a missing customer
id, a service stock code and a cross-sheet exact duplicate.
"""
import csv
import importlib.util
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location(
    "download_real_data", ROOT / "scripts" / "download_real_data.py")
real = importlib.util.module_from_spec(spec)
spec.loader.exec_module(real)

FIXTURE = ROOT / "tests" / "fixtures" / "real_invoice_lines_sample.csv"


def load_fixture():
    with open(FIXTURE, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def test_fixture_classification():
    seen = set()
    reasons = [real.classify_reject(r, seen) for r in load_fixture()]
    assert reasons == [
        None,                                     # normal sale
        None,                                     # cancellation kept as return
        None,                                     # missing customer -> Unknown/Guest
        "non_product_stock_code",                 # POST postage
        "negative_quantity_non_cancellation",
        "non_product_stock_code",                 # gift voucher
        "duplicate_exact_row",                    # cross-sheet overlap
        None,                                     # zero price + no description kept
        "negative_price",
        "missing_key",
    ]


def test_cancellation_detection():
    assert real.is_cancellation("C536379")
    assert not real.is_cancellation("536365")
    assert not real.is_cancellation("")


def test_non_product_codes():
    for code in ("POST", "DOT", "BANK CHARGES", "TEST001", "gift_0001_30"):
        assert real.is_non_product(code)
    for code in ("85123A", "15056BL", "DCGS0058"):
        assert not real.is_non_product(code)


def test_row_to_record_normalizes_excel_types():
    record = real.row_to_record(
        ("536365", "85123A", "HEART", 6, datetime(2010, 12, 1, 8, 26),
         2.55, 17850.0, "United Kingdom"),
        "Year 2010-2011", 2)
    assert record["invoice_date"] == "2010-12-01 08:26:00"
    assert record["customer_id"] == "17850"
    assert record["quantity"] == "6"
    assert record["source_sheet"] == "Year 2010-2011"
    assert record["row_number"] == "2"


def test_missing_customer_is_not_quarantined():
    record = load_fixture()[2]
    assert record["customer_id"] == ""
    assert real.classify_reject(record, set()) is None
