#!/usr/bin/env python3
"""Summarize factual output states for a complete VisEval run."""

from __future__ import annotations

import argparse
import csv
import json
import statistics
from collections import Counter, defaultdict
from pathlib import Path


def state(record: dict) -> str:
    if record.get("status") != "succeeded":
        return "api_failed"
    parsed = record.get("parsed_output")
    if not isinstance(parsed, dict):
        return "parse_failed"
    if parsed.get("answerable") is False:
        return "refused"
    if not isinstance(parsed.get("spec"), dict):
        return "missing_spec"
    return "spec_generated"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    with args.manifest.open("r", encoding="utf-8-sig", newline="") as handle:
        manifest = {row["sample_id"]: row for row in csv.DictReader(handle)}
    records = [
        json.loads(line)
        for line in args.run.read_text(encoding="utf-8-sig").splitlines()
        if line.strip()
    ]

    state_counts = Counter(state(record) for record in records)
    latencies = [
        float(record["latency_seconds"])
        for record in records
        if record.get("latency_seconds") is not None
    ]
    usage = Counter()
    for record in records:
        current = record.get("usage") or {}
        for field in (
            "prompt_tokens",
            "completion_tokens",
            "total_tokens",
            "prompt_cache_hit_tokens",
            "prompt_cache_miss_tokens",
        ):
            usage[field] += int(current.get(field, 0) or 0)

    strata: dict[str, Counter] = defaultdict(Counter)
    charts: dict[str, Counter] = defaultdict(Counter)
    hardness: dict[str, Counter] = defaultdict(Counter)
    for record in records:
        row = manifest[record["sample_id"]]
        gold = json.loads(row["gold_semantics_json"])
        output_state = state(record)
        strata[row["stratum"]][output_state] += 1
        charts[gold["chart_type"]][output_state] += 1
        hardness[gold["hardness"]][output_state] += 1

    cache_hit = usage["prompt_cache_hit_tokens"]
    cache_miss = usage["prompt_cache_miss_tokens"]
    completion = usage["completion_tokens"]
    estimated_cost_usd = (
        cache_hit / 1_000_000 * 0.0028
        + cache_miss / 1_000_000 * 0.14
        + completion / 1_000_000 * 0.28
    )
    summary = {
        "records": len(records),
        "unique_keys": len(
            {(record["sample_id"], int(record.get("repetition", 1))) for record in records}
        ),
        "state_counts": dict(state_counts),
        "state_definitions": {
            "api_failed": "request exhausted configured transport retries",
            "parse_failed": "API returned but the required top-level JSON object was not parsed",
            "refused": "parsed answerable=false and no generated chart is counted",
            "missing_spec": "parsed output did not contain a Vega-Lite object",
            "spec_generated": "a Vega-Lite object exists; this is not a correctness judgment",
        },
        "usage": dict(usage),
        "estimated_cost_usd_at_documented_2026_07_30_rates": round(
            estimated_cost_usd, 6
        ),
        "latency_seconds": {
            "count": len(latencies),
            "mean": round(statistics.fmean(latencies), 4) if latencies else None,
            "median": round(statistics.median(latencies), 4) if latencies else None,
            "max": round(max(latencies), 4) if latencies else None,
        },
        "by_table_stratum": {key: dict(value) for key, value in sorted(strata.items())},
        "by_chart_type": {key: dict(value) for key, value in sorted(charts.items())},
        "by_hardness": {key: dict(value) for key, value in sorted(hardness.items())},
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
