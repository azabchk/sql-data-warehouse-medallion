#!/usr/bin/env python3
"""Run sql/quality/quality_checks.sql and fail if any check fails.

Connection comes from DATABASE_URL, defaulting to the Docker Compose
warehouse on localhost:5434.
"""
import os
import sys
from pathlib import Path

import psycopg2

DEFAULT_URL = "postgresql://warehouse:warehouse@localhost:5434/warehouse"
SQL_FILE = Path(__file__).resolve().parents[1] / "sql" / "quality" / "quality_checks.sql"


def main() -> int:
    conn = psycopg2.connect(os.environ.get("DATABASE_URL", DEFAULT_URL))
    with conn, conn.cursor() as cur:
        cur.execute(SQL_FILE.read_text(encoding="utf-8"))
        rows = cur.fetchall()
    failed = 0
    for name, status, details in rows:
        print(f"[{status}] {name}: {details}")
        failed += status != "PASS"
    print(f"\n{len(rows) - failed}/{len(rows)} quality checks passed.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
