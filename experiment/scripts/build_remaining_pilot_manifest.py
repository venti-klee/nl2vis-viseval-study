#!/usr/bin/env python3
"""Create the Pilot-40 rows not already present in a completed subset manifest."""

from __future__ import annotations

import argparse
import csv
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--all", type=Path, required=True)
    parser.add_argument("--completed", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    with args.all.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        rows = list(reader)
        fieldnames = reader.fieldnames
    if not fieldnames:
        raise ValueError("all-cases manifest has no columns")

    with args.completed.open("r", encoding="utf-8-sig", newline="") as handle:
        completed_ids = {row["sample_id"] for row in csv.DictReader(handle)}

    remaining = [row for row in rows if row["sample_id"] not in completed_ids]
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=fieldnames,
            quoting=csv.QUOTE_ALL,
        )
        writer.writeheader()
        writer.writerows(remaining)

    print(f"all={len(rows)}, completed={len(completed_ids)}, remaining={len(remaining)}")


if __name__ == "__main__":
    main()
