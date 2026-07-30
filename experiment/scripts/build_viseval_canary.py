#!/usr/bin/env python3
"""Build a deterministic VisEval canary covering chart and table strata."""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    source = Path(args.manifest)
    output = Path(args.output)
    with source.open("r", encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))

    chart_types = sorted(
        {json.loads(row["gold_semantics_json"])["chart_type"] for row in rows}
    )
    selected: list[dict[str, str]] = []
    used_ids: set[str] = set()

    # Select one single-table and one multi-table case per chart type where possible.
    # Within a stratum, prefer a hardness value that is currently least represented.
    hardness_counts: Counter[str] = Counter()
    for chart_type in chart_types:
        for stratum in ("single_table", "multiple_table"):
            candidates = []
            for row in rows:
                gold = json.loads(row["gold_semantics_json"])
                if gold["chart_type"] == chart_type and row["stratum"] == stratum:
                    candidates.append((hardness_counts[gold["hardness"]], row["sample_id"], row, gold))
            if not candidates:
                continue
            _, _, chosen, gold = sorted(candidates, key=lambda item: (item[0], item[1]))[0]
            if chosen["sample_id"] not in used_ids:
                selected.append(chosen)
                used_ids.add(chosen["sample_id"])
                hardness_counts[gold["hardness"]] += 1

    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(selected)

    summary = {
        "count": len(selected),
        "sample_ids": [row["sample_id"] for row in selected],
        "chart_type_counts": dict(
            Counter(json.loads(row["gold_semantics_json"])["chart_type"] for row in selected)
        ),
        "stratum_counts": dict(Counter(row["stratum"] for row in selected)),
        "hardness_counts": dict(
            Counter(json.loads(row["gold_semantics_json"])["hardness"] for row in selected)
        ),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
