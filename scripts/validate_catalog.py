#!/usr/bin/env python3
"""Catalog completeness gate: every table/view created in sql/ must
be documented in docs/data_catalog.md or docs/real_data.md."""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PATTERN = re.compile(
    r"CREATE (?:OR REPLACE )?(?:TABLE|VIEW) (?:IF NOT EXISTS )?([a-z_]+\.[a-z_]+)")


def undocumented(root=ROOT):
    created = set()
    for sql in (root / "sql").rglob("*.sql"):
        created.update(PATTERN.findall(sql.read_text(encoding="utf-8")))
    docs = ""
    for doc in ("docs/data_catalog.md", "docs/real_data.md"):
        docs += (root / doc).read_text(encoding="utf-8")
    return sorted(name for name in created if name not in docs)


def main() -> int:
    missing = undocumented()
    if missing:
        print("Undocumented tables/views:", ", ".join(missing))
        return 1
    print("Catalog complete: every created table/view is documented.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
