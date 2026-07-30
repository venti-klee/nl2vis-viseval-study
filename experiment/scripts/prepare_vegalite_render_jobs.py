#!/usr/bin/env python3
"""Prepare lightweight JSONL render jobs without embedding full CSV contents."""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    with args.manifest.open("r", encoding="utf-8-sig", newline="") as handle:
        manifest = {row["sample_id"]: row for row in csv.DictReader(handle)}

    args.output.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with args.input.open("r", encoding="utf-8-sig") as source, args.output.open(
        "w", encoding="utf-8"
    ) as target:
        for line in source:
            if not line.strip():
                continue
            record = json.loads(line)
            parsed = record.get("parsed_output")
            spec = parsed.get("spec") if isinstance(parsed, dict) else None
            row = manifest[record["sample_id"]]
            tables = [
                {
                    "name": table["name"],
                    "path": table["path"],
                }
                for table in json.loads(row["tables_json"])
            ]
            target.write(
                json.dumps(
                    {
                        "sample_id": record["sample_id"],
                        "spec": spec if isinstance(spec, dict) else None,
                        "tables": tables,
                    },
                    ensure_ascii=False,
                )
                + "\n"
            )
            count += 1
    print(f"prepared={count}")


if __name__ == "__main__":
    main()
