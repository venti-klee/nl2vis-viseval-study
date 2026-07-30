#!/usr/bin/env python3
"""Build the paired schema-only versus full-data ablation manifest."""

from __future__ import annotations

import csv
import json
from pathlib import Path


EXCLUSIONS = {
    "nvbench2-test-608": "upstream year conversion is already corrupted",
    "nvbench2-test-647": "4.07 MB CSV is too close to the 1M-token context limit",
    "viseval-293": "serialized full table is 3.18M characters and leaves too little context headroom",
    "robust-316-original": "serialized full table is 3.18M characters and leaves too little context headroom",
    "robust-316-variant": "serialized full table is 3.18M characters and leaves too little context headroom",
}


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    source = root / "data/pilot/pilot_20_deepseek.csv"
    destination = root / "data/pilot/pilot_15_input_ablation.csv"
    exclusions_path = root / "data/pilot/pilot_15_input_ablation_exclusions.csv"

    with source.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        rows = list(reader)
        fieldnames = reader.fieldnames
    if not fieldnames:
        raise ValueError("source manifest has no columns")

    included = [row for row in rows if row["sample_id"] not in EXCLUSIONS]
    with destination.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, quoting=csv.QUOTE_ALL)
        writer.writeheader()
        writer.writerows(included)

    with exclusions_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(
            handle, fieldnames=["sample_id", "reason", "data_bytes"]
        )
        writer.writeheader()
        for row in rows:
            sample_id = row["sample_id"]
            if sample_id not in EXCLUSIONS:
                continue
            data_bytes = 0
            for table in json.loads(row["tables_json"]):
                data_bytes += (root / table["path"]).stat().st_size
            writer.writerow(
                {
                    "sample_id": sample_id,
                    "reason": EXCLUSIONS[sample_id],
                    "data_bytes": data_bytes,
                }
            )

    print(f"included={len(included)}, excluded={len(EXCLUSIONS)}")


if __name__ == "__main__":
    main()
