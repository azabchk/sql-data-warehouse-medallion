#!/usr/bin/env python3
"""Observability alert logic: thresholds over audit metrics.

Prints a JSON alert payload (what a webhook would receive; no real
webhook or secret is configured) and exits 2 when any threshold is
breached, 0 otherwise. Thresholds: any failed load in 7 days,
reject rate above 20% on the latest silver load, freshness older
than 48 hours.
"""
import json
import os
import sys

import psycopg2

DEFAULT_URL = "postgresql://warehouse:warehouse@localhost:5434/warehouse"


def evaluate(metrics):
    alerts = []
    if metrics.get("failures_7d", 0) > 0:
        alerts.append({"alert": "load_failures_7d",
                       "value": metrics["failures_7d"], "threshold": 0})
    if metrics.get("reject_rate", 0) > 0.20:
        alerts.append({"alert": "reject_rate_high",
                       "value": round(metrics["reject_rate"], 4),
                       "threshold": 0.20})
    if metrics.get("freshness_hours", 0) > 48:
        alerts.append({"alert": "data_stale",
                       "value": round(metrics["freshness_hours"], 1),
                       "threshold": 48})
    return alerts


def main() -> int:
    conn = psycopg2.connect(os.environ.get("DATABASE_URL", DEFAULT_URL))
    with conn, conn.cursor() as cur:
        cur.execute("""SELECT count(*) FROM audit.load_runs
                       WHERE status <> 'success'
                         AND started_at > now() - interval '7 days'""")
        failures = cur.fetchone()[0]
        cur.execute("""SELECT rows_read, rows_rejected FROM audit.load_runs
                       WHERE layer = 'silver' ORDER BY run_id DESC LIMIT 1""")
        read, rejected = cur.fetchone() or (0, 0)
        cur.execute("""SELECT extract(epoch FROM now() - max(finished_at)) / 3600
                       FROM audit.load_runs""")
        freshness = cur.fetchone()[0] or 0
    metrics = {"failures_7d": failures,
               "reject_rate": (rejected / read) if read else 0,
               "freshness_hours": float(freshness)}
    alerts = evaluate(metrics)
    print(json.dumps({"metrics": metrics, "alerts": alerts}, indent=2))
    return 2 if alerts else 0


if __name__ == "__main__":
    sys.exit(main())
