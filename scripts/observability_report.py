#!/usr/bin/env python3
"""Render the observability views as Markdown + standalone HTML reports.

Reads audit.pipeline_metrics, audit.latest_loads, audit.data_freshness
and gold totals; writes reports/observability.md and
reports/observability.html (CI uploads both as artifacts; the Airflow
DAG can run this daily). No external assets in the HTML.
"""
import html
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

import psycopg2

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_URL = "postgresql://warehouse:warehouse@localhost:5434/warehouse"


def fetch(cur, sql):
    cur.execute(sql)
    cols = [d[0] for d in cur.description]
    return cols, cur.fetchall()


def md_table(cols, rows) -> str:
    lines = ["| " + " | ".join(cols) + " |",
             "|" + "---|" * len(cols)]
    for row in rows:
        lines.append("| " + " | ".join(
            "" if v is None else str(v) for v in row) + " |")
    return "\n".join(lines)


def html_table(cols, rows) -> str:
    head = "".join(f"<th>{html.escape(c)}</th>" for c in cols)
    body = "".join(
        "<tr>" + "".join(
            f"<td>{'' if v is None else html.escape(str(v))}</td>"
            for v in row) + "</tr>"
        for row in rows)
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def main() -> int:
    conn = psycopg2.connect(os.environ.get("DATABASE_URL", DEFAULT_URL))
    sections = []
    with conn, conn.cursor() as cur:
        sections.append(("Data freshness", *fetch(
            cur, "SELECT * FROM audit.data_freshness")))
        sections.append(("Pipeline metrics by layer", *fetch(
            cur, "SELECT * FROM audit.pipeline_metrics ORDER BY layer")))
        sections.append(("Latest load per table", *fetch(
            cur, "SELECT * FROM audit.latest_loads ORDER BY layer, table_name")))
        sections.append(("Gold totals", *fetch(cur, """
            SELECT (SELECT count(*) FROM gold.dim_customers) AS customers,
                   (SELECT count(*) FROM gold.dim_products) AS products,
                   (SELECT count(*) FROM gold.fact_sales) AS fact_rows,
                   (SELECT sum(sales_amount) FROM gold.fact_sales) AS revenue,
                   (SELECT count(*) FROM quarantine.rejected_rows)
                       AS quarantined_rows""")))
        sections.append(("Current watermark", *fetch(
            cur, "SELECT * FROM audit.watermarks ORDER BY source_table")))
        sections.append(("Failures last 7 days", *fetch(cur, """
            SELECT count(*) AS failed_loads FROM audit.load_runs
            WHERE status <> 'success'
              AND started_at > now() - interval '7 days'""")))
        sections.append(("Last run", *fetch(cur, """
            SELECT batch_id, layer, table_name, rows_read, rows_loaded,
                   rows_rejected AS quarantined, status, finished_at
            FROM audit.load_runs ORDER BY run_id DESC LIMIT 1""")))
        sections.append(("Quarantine by reason", *fetch(cur, """
            SELECT source_table, reason, count(*) AS rows
            FROM quarantine.rejected_rows
            GROUP BY source_table, reason
            ORDER BY rows DESC""")))
    generated = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    reports = ROOT / "reports"
    reports.mkdir(exist_ok=True)

    md = [f"# Warehouse observability report\n\nGenerated {generated}.\n"]
    for title, cols, rows in sections:
        md.append(f"## {title}\n\n{md_table(cols, rows)}\n")
    (reports / "observability.md").write_text("\n".join(md), encoding="utf-8")

    body = "".join(
        f"<h2>{html.escape(title)}</h2>{html_table(cols, rows)}"
        for title, cols, rows in sections)
    page = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>Warehouse observability report</title>
<style>
body {{ font-family: system-ui, sans-serif; margin: 2rem; color: #1a1a1a; }}
table {{ border-collapse: collapse; margin-bottom: 2rem; }}
th, td {{ border: 1px solid #ccc; padding: 4px 10px; text-align: left;
          font-size: 14px; }}
th {{ background: #f0f0f0; }}
</style></head><body>
<h1>Warehouse observability report</h1>
<p>Generated {generated} from audit + gold tables.</p>
{body}
</body></html>
"""
    (reports / "observability.html").write_text(page, encoding="utf-8")
    print(f"wrote {reports / 'observability.md'} and "
          f"{reports / 'observability.html'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
