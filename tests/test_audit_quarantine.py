"""Unit tests for the scripted independent quarantine audit.

CI never downloads the UCI dataset, so these run the audit's
independent classifier/sampler on synthetic rows shaped like the real
source. The full 100-row audit against the raw workbook is
scripts/audit_quarantine.py, run locally after make real-download.
"""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location(
    "audit_quarantine", ROOT / "scripts" / "audit_quarantine.py")
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)

SALE = ("536365", "85123A", "WHITE HANGING HEART", "6",
        "2010-12-01 08:26:00", "2.55", "17850", "United Kingdom")
POSTAGE = ("536365", "POST", "POSTAGE", "1",
           "2010-12-01 08:26:00", "18", "17850", "United Kingdom")
ADJUSTMENT = ("536400", "85123A", "WHITE HANGING HEART", "-2",
              "2010-12-01 09:00:00", "0", "", "United Kingdom")


def test_audit_classifies_each_sub_reason():
    rows = [
        ("Year 2009-2010", 2, SALE),
        ("Year 2009-2010", 3, SALE),        # within-sheet repeat
        ("Year 2010-2011", 2, SALE),        # cross-sheet overlap
        ("Year 2010-2011", 3, POSTAGE),
        ("Year 2010-2011", 4, ADJUSTMENT),
    ]
    pools, population, total = audit.audit_rows(rows)
    assert total == 5
    assert population["duplicate_within_sheet"] == 1
    assert population["duplicate_cross_sheet"] == 1
    assert population["non_product_stock_code"] == 1
    assert population["negative_quantity_non_cancellation"] == 1
    for records in pools.values():
        assert all(audit.confirm(r) for r in records)


def test_audit_sampling_is_balanced_and_seeded():
    pools = {reason: [{"reason": reason, "n": i} for i in range(50)]
             for reason in audit.REASONS}
    first = audit.sample_pools(pools)
    second = audit.sample_pools(pools)
    assert all(len(v) == 25 for v in first.values())
    assert first == second  # same seed, same sample
