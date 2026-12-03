#!/usr/bin/env python3
"""Validate source CSVs against the YAML data contracts in contracts/.

Schema drift fails the run (exit 1): a missing, renamed, extra, or
reordered column; a value outside accepted_values; a non-nullable column
containing empties; or a value that does not match its declared type
shape. Calendar-invalid YYYYMMDD dates (20231345) match the shape and
pass here on purpose -- silver nulls and counts them.

Usage: python3 scripts/validate_contracts.py [--root DIR]
"""
import argparse
import csv
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
TYPE_PATTERNS = {
    "integer": re.compile(r"^-?[0-9]+$"),
    "decimal": re.compile(r"^-?[0-9]+(\.[0-9]+)?$"),
    "date_yyyymmdd": re.compile(r"^[0-9]{8}$"),
    "string": None,
}


def validate_contract(contract: dict, root: Path) -> list[str]:
    """Return a list of drift/violation messages for one contract."""
    errors: list[str] = []
    path = root / contract["file"]
    if not path.exists():
        return [f"{contract['source']}: file not found: {contract['file']}"]
    with path.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        header = reader.fieldnames or []
        rows = list(reader)
    expected = [c["name"] for c in contract["columns"]]
    if header != expected:
        errors.append(
            f"{contract['source']}: schema drift, header {header} "
            f"!= contract {expected}")
        return errors  # column checks would be meaningless after drift
    for col in contract["columns"]:
        pattern = TYPE_PATTERNS[col["type"]]
        accepted = col.get("accepted_values")
        for i, row in enumerate(rows, start=2):  # line 1 is the header
            value = row[col["name"]]
            if value == "" or value is None:
                if not col.get("nullable", True):
                    errors.append(
                        f"{contract['source']}.{col['name']} line {i}: "
                        "empty value in non-nullable column")
                continue
            if accepted is not None and value not in accepted:
                errors.append(
                    f"{contract['source']}.{col['name']} line {i}: "
                    f"value {value!r} not in accepted_values")
            elif pattern is not None and not pattern.match(value.strip()):
                errors.append(
                    f"{contract['source']}.{col['name']} line {i}: "
                    f"value {value!r} does not match type {col['type']}")
            if len(errors) > 20:
                errors.append("... further errors suppressed")
                return errors
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT,
                        help="repo root containing contracts/ and datasets/")
    args = parser.parse_args()
    contract_files = sorted((args.root / "contracts").glob("*.yml"))
    if not contract_files:
        print("No contracts found.", file=sys.stderr)
        return 1
    failed = 0
    for cf in contract_files:
        contract = yaml.safe_load(cf.read_text(encoding="utf-8"))
        errors = validate_contract(contract, args.root)
        if errors:
            failed += 1
            print(f"[FAIL] {contract['source']} ({cf.name})")
            for e in errors:
                print(f"       {e}")
        else:
            print(f"[PASS] {contract['source']} matches {cf.name}")
    print(f"\n{len(contract_files) - failed}/{len(contract_files)} "
          "contracts satisfied.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
