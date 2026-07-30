#!/usr/bin/env python3
"""Repair an accidentally duplicated run without hiding the duplicate evidence."""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--duplicate-audit", type=Path, required=True)
    parser.add_argument("--summary", type=Path, required=True)
    args = parser.parse_args()

    with args.manifest.open("r", encoding="utf-8-sig", newline="") as handle:
        expected_ids = [row["sample_id"] for row in csv.DictReader(handle)]
    expected = {(sample_id, 1) for sample_id in expected_ids}

    records: list[dict] = []
    malformed: list[dict] = []
    with args.input.open("r", encoding="utf-8-sig") as handle:
        for line_number, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError as exc:
                malformed.append(
                    {"line_number": line_number, "error": str(exc), "raw_line": line}
                )
                continue
            record["_source_line_number"] = line_number
            records.append(record)

    groups: dict[tuple[str, int], list[dict]] = defaultdict(list)
    for record in records:
        key = (record["sample_id"], int(record.get("repetition", 1)))
        groups[key].append(record)

    retained: list[dict] = []
    duplicate_audit: list[dict] = []
    for key, items in groups.items():
        ordered = sorted(
            items,
            key=lambda item: (
                float(item.get("started_at_unix", float("inf"))),
                item["_source_line_number"],
            ),
        )
        keep = ordered[0]
        retained.append(keep)
        if len(ordered) > 1:
            duplicate_audit.append(
                {
                    "sample_id": key[0],
                    "repetition": key[1],
                    "retained_run_id": keep.get("run_id"),
                    "retained_started_at_unix": keep.get("started_at_unix"),
                    "discarded": [
                        {
                            "run_id": item.get("run_id"),
                            "started_at_unix": item.get("started_at_unix"),
                            "status": item.get("status"),
                            "source_line_number": item["_source_line_number"],
                        }
                        for item in ordered[1:]
                    ],
                }
            )

    retained.sort(
        key=lambda item: (
            float(item.get("started_at_unix", float("inf"))),
            item["_source_line_number"],
        )
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8") as handle:
        for record in retained:
            record.pop("_source_line_number", None)
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")

    args.duplicate_audit.parent.mkdir(parents=True, exist_ok=True)
    with args.duplicate_audit.open("w", encoding="utf-8") as handle:
        for record in duplicate_audit:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
        for item in malformed:
            handle.write(
                json.dumps({"malformed_source_line": item}, ensure_ascii=False) + "\n"
            )

    observed = set(groups)
    summary = {
        "source_records": len(records),
        "malformed_source_lines": len(malformed),
        "unique_records": len(retained),
        "duplicate_keys": len(duplicate_audit),
        "duplicate_extra_records": sum(len(items) - 1 for items in groups.values()),
        "missing_count": len(expected - observed),
        "missing_keys": sorted(expected - observed),
        "unexpected_count": len(observed - expected),
        "unexpected_keys": sorted(observed - expected),
        "retention_rule": "earliest started_at_unix, then earliest source line",
        "status_counts_after_deduplication": dict(
            Counter(record.get("status", "missing") for record in retained)
        ),
    }
    args.summary.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
