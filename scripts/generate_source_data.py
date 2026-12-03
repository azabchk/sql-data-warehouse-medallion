#!/usr/bin/env python3
"""Generate deterministic synthetic CRM + ERP source files.

The data is intentionally dirty: duplicates, null keys, inconsistent casing
and whitespace, invalid dates, orphan foreign keys, and inconsistent sales
amounts. The silver layer is responsible for cleaning every issue created
here. Seed is fixed so row counts are reproducible.
"""
import csv
import json
import random
from datetime import date, timedelta
from pathlib import Path

SEED = 42
ROOT = Path(__file__).resolve().parents[1]
CRM = ROOT / "datasets" / "source_crm"
ERP = ROOT / "datasets" / "source_erp"

FIRST = ["Ahmed", "Sara", "Omar", "Lena", "Jonas", "Maria", "Ivan", "Anna",
         "Karl", "Nina", "Paul", "Emma", "Lucas", "Mia", "Noah", "Ava",
         "Liam", "Zoe", "Felix", "Laura"]
LAST = ["Azab", "Hassan", "Novak", "Mueller", "Smith", "Khan", "Petrov",
        "Brown", "Fischer", "Ali", "Weber", "Costa", "Rossi", "Dubois",
        "Silva", "Kim", "Park", "Ivanov", "Sokolov", "Haddad"]
COUNTRIES = ["Germany", "DE", "United States", "US", "USA", "Egypt", "EG",
             "Uzbekistan", "UZ", "France", "FR", "United Kingdom", "UK"]
CATEGORIES = [
    ("CAT-01", "Bikes", "Road Bikes"), ("CAT-02", "Bikes", "Mountain Bikes"),
    ("CAT-03", "Bikes", "Touring Bikes"), ("CAT-04", "Components", "Frames"),
    ("CAT-05", "Components", "Wheels"), ("CAT-06", "Components", "Brakes"),
    ("CAT-07", "Clothing", "Jerseys"), ("CAT-08", "Clothing", "Shorts"),
    ("CAT-09", "Accessories", "Helmets"), ("CAT-10", "Accessories", "Lights"),
    ("CAT-11", "Accessories", "Locks"), ("CAT-12", "Accessories", "Bags"),
]
PRODUCT_WORDS = ["Aero", "Trail", "Urban", "Carbon", "Steel", "Velocity",
                 "Summit", "Echo", "Nomad", "Pulse"]


def write_csv(path: Path, header: list[str], rows: list[list]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(header)
        writer.writerows(rows)
    print(f"{path.relative_to(ROOT)}: {len(rows)} rows")


def main() -> None:
    rng = random.Random(SEED)
    # Measured defect manifest: every injected defect is counted here so the
    # pipeline can prove detection (scripts/defect_report.py compares these
    # numbers against quarantine / corrected counts in the warehouse).
    defects = {
        "duplicate_customers": 0, "null_customer_ids": 0,
        "duplicate_products": 0, "negative_product_costs": 0,
        "duplicate_sales": 0, "orphan_customer_sales": 0,
        "orphan_product_sales": 0, "invalid_order_dates": 0,
        "inconsistent_sales_amounts": 0, "null_sales_amounts": 0,
        "duplicate_locations": 0, "duplicate_demographics": 0,
        "future_birth_dates": 0,
    }

    # --- CRM customers: 1000 clean + 25 duplicates + 10 null-id rows = 1035
    customers = []
    for i in range(1000):
        cid = 10001 + i
        first, last = rng.choice(FIRST), rng.choice(LAST)
        # Dirty casing / whitespace on a deterministic subset.
        if i % 17 == 0:
            first = f"  {first.upper()} "
        if i % 23 == 0:
            last = last.lower()
        gender = rng.choice(["M", "F", "Male", "Female", "m", "f", ""])
        marital = rng.choice(["S", "M", "Single", "Married", ""])
        created = date(2015, 1, 1) + timedelta(days=rng.randrange(0, 3650))
        customers.append([cid, first, last,
                          f"{first.strip().lower()}.{last.strip().lower()}{cid}@example.com",
                          gender, marital, created.strftime("%Y%m%d")])
    defects["duplicate_customers"] = 25
    for row in customers[:25]:  # duplicates with a later created_date
        dup = list(row)
        dup[1] = f" {str(row[1]).strip().title()} "
        dup[6] = "20250115"
        customers.append(dup)
    defects["null_customer_ids"] = 10
    for _ in range(10):  # null customer id
        customers.append(["", "Ghost", "Row", "", "M", "S", "20240101"])
    write_csv(CRM / "customers.csv",
              ["customer_id", "first_name", "last_name", "email", "gender",
               "marital_status", "created_date"], customers)

    # --- CRM products: 120 clean + 10 duplicates = 130
    products, prices = [], {}
    for i in range(120):
        key = f"PRD-{i + 1:03d}"
        cat = CATEGORIES[i % len(CATEGORIES)][0]
        cost = round(rng.uniform(10, 2500), 2)
        if i % 31 == 0:
            cost = -abs(cost)  # dirty negative cost
            defects["negative_product_costs"] += 1
        line = rng.choice(["R", "M", "T", "S", "Road", "Mountain", ""])
        start = date(2020, 1, 1) + timedelta(days=rng.randrange(0, 1400))
        name = f"{rng.choice(PRODUCT_WORDS)} {CATEGORIES[i % len(CATEGORIES)][2][:-1]} {i + 1}"
        if i % 19 == 0:
            name = f"  {name.upper()} "
        products.append([i + 1, key, name, cat, cost, line,
                         start.strftime("%Y%m%d"), ""])
        prices[key] = round(abs(cost) * 1.6, 2)
    defects["duplicate_products"] = 10
    products.extend([list(r) for r in products[:10]])
    write_csv(CRM / "products.csv",
              ["product_id", "product_key", "product_name", "category_id",
               "cost", "product_line", "start_date", "end_date"], products)

    # --- CRM sales: 5000 base + 50 duplicates + 80 orphans = 5130
    sales = []
    for i in range(5000):
        cid = 10001 + rng.randrange(1000)
        pkey = f"PRD-{rng.randrange(120) + 1:03d}"
        qty = rng.randrange(1, 6)
        price = prices[pkey]
        amount = round(qty * price, 2)
        order = date(2023, 1, 1) + timedelta(days=rng.randrange(0, 1000))
        order_s = order.strftime("%Y%m%d")
        if i % 167 == 0:
            order_s = "20231345"  # invalid date (month 13)
            defects["invalid_order_dates"] += 1
        if i % 50 == 0:
            amount = round(amount * 0.5, 2)  # inconsistent amount
            defects["inconsistent_sales_amounts"] += 1
        if i % 100 == 25:
            amount = ""  # null amount
            defects["null_sales_amounts"] += 1
        sales.append([f"SO{100000 + i}", pkey, cid, order_s,
                      (order + timedelta(days=3)).strftime("%Y%m%d"),
                      (order + timedelta(days=10)).strftime("%Y%m%d"),
                      amount, qty, price])
    defects["duplicate_sales"] = 50
    sales.extend([list(r) for r in sales[:50]])  # exact duplicates
    defects["orphan_customer_sales"] = 40
    for i in range(40):  # orphan customers
        sales.append([f"SO9000{i:02d}", "PRD-001", 999999, "20240601",
                      "20240604", "20240611", 100, 1, 100])
    defects["orphan_product_sales"] = 40
    for i in range(40):  # orphan products
        sales.append([f"SO9100{i:02d}", "PRD-999", 10001, "20240601",
                      "20240604", "20240611", 100, 1, 100])
    write_csv(CRM / "sales.csv",
              ["order_number", "product_key", "customer_id", "order_date",
               "ship_date", "due_date", "sales_amount", "quantity", "price"],
              sales)

    # --- ERP customer locations: 950 + 20 duplicates = 970
    locations = [[10001 + i, rng.choice(COUNTRIES)] for i in range(950)]
    defects["duplicate_locations"] = 20
    locations.extend([list(r) for r in locations[:20]])
    write_csv(ERP / "customer_locations.csv",
              ["customer_id", "country"], locations)

    # --- ERP demographics: 980 + 15 duplicates = 995
    demographics = []
    for i in range(980):
        birth = date(1960, 1, 1) + timedelta(days=rng.randrange(0, 16000))
        birth_s = birth.strftime("%Y%m%d")
        if i % 49 == 0:
            birth_s = "20990101"  # future birth date
            defects["future_birth_dates"] += 1
        demographics.append([10001 + i, birth_s,
                             rng.choice(["M", "F", "Male", "Female", ""])])
    defects["duplicate_demographics"] = 15
    demographics.extend([list(r) for r in demographics[:15]])
    write_csv(ERP / "customer_demographics.csv",
              ["customer_id", "birth_date", "gender"], demographics)

    # --- ERP product categories: 12
    categories = [[cid, cat, sub, rng.choice(["Yes", "No"])]
                  for cid, cat, sub in CATEGORIES]
    manifest = ROOT / "datasets" / "defect_manifest.json"
    manifest.write_text(json.dumps(defects, indent=2) + "\n", encoding="utf-8")
    print(f"datasets/defect_manifest.json: {sum(defects.values())} injected defects")
    write_csv(ERP / "product_categories.csv",
              ["category_id", "category", "subcategory", "maintenance_required"],
              categories)


if __name__ == "__main__":
    main()
