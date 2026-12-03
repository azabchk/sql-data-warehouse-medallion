#!/usr/bin/env python3
"""Generate docs/assets/monthly_revenue.svg from real gold data.

Pure-stdlib SVG bar chart (no matplotlib dependency, no fake screenshot):
monthly revenue from gold.fact_sales, same query as
sql/analytics/01_monthly_revenue.sql.
"""
import os
import sys
from pathlib import Path

import psycopg2

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_URL = "postgresql://warehouse:warehouse@localhost:5434/warehouse"


def main() -> int:
    conn = psycopg2.connect(os.environ.get("DATABASE_URL", DEFAULT_URL))
    with conn, conn.cursor() as cur:
        cur.execute("""
            SELECT date_trunc('month', order_date)::DATE AS month,
                   sum(sales_amount) AS revenue
            FROM gold.fact_sales
            WHERE order_date IS NOT NULL
            GROUP BY 1 ORDER BY 1""")
        rows = [(r[0].strftime("%Y-%m"), float(r[1])) for r in cur.fetchall()]
    if not rows:
        print("no gold data; run the pipeline first", file=sys.stderr)
        return 1
    width, height, pad = 960, 420, 56
    chart_w, chart_h = width - 2 * pad, height - 2 * pad
    max_rev = max(r[1] for r in rows)
    bar_w = chart_w / len(rows)
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" '
        f'height="{height}" viewBox="0 0 {width} {height}">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        f'<text x="{pad}" y="30" font-family="sans-serif" font-size="18" '
        'font-weight="bold" fill="#1a1a1a">Monthly revenue '
        '(gold.fact_sales, synthetic demo data)</text>',
    ]
    for i, (month, revenue) in enumerate(rows):
        h = chart_h * revenue / max_rev
        x = pad + i * bar_w
        y = pad + chart_h - h
        parts.append(
            f'<rect x="{x + 1:.1f}" y="{y:.1f}" width="{bar_w - 2:.1f}" '
            f'height="{h:.1f}" fill="#2f6f4f">'
            f'<title>{month}: {revenue:,.2f}</title></rect>')
        if i % 3 == 0:
            parts.append(
                f'<text x="{x + bar_w / 2:.1f}" y="{height - pad + 18}" '
                'font-family="sans-serif" font-size="11" fill="#444" '
                f'text-anchor="middle">{month}</text>')
    parts.append(
        f'<line x1="{pad}" y1="{pad + chart_h}" x2="{width - pad}" '
        f'y2="{pad + chart_h}" stroke="#999"/>')
    parts.append(
        f'<text x="{pad}" y="{pad - 8}" font-family="sans-serif" '
        f'font-size="12" fill="#444">peak month {max_rev:,.0f}</text>')
    parts.append("</svg>")
    out = ROOT / "docs" / "assets" / "monthly_revenue.svg"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(parts), encoding="utf-8")
    print(f"wrote {out} ({len(rows)} months)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
