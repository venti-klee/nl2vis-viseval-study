#!/usr/bin/env python3
"""Create a reproducible preflight audit for the complete VisEval benchmark."""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path
from typing import Any


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8-sig").splitlines()
        if line.strip()
    ]


def condition_stats(records: list[dict[str, Any]]) -> dict[str, Any]:
    tokens = sorted(record["estimated_tokens_at_0_3_per_char"] for record in records)
    quantile = lambda p: tokens[min(len(tokens) - 1, int(len(tokens) * p))]
    total = sum(tokens)
    return {
        "samples": len(tokens),
        "estimated_input_tokens_total": total,
        "estimated_input_tokens_mean": round(total / len(tokens)),
        "p50": quantile(0.50),
        "p90": quantile(0.90),
        "p95": quantile(0.95),
        "p99": quantile(0.99),
        "max": max(tokens),
        "over_200k": sum(value > 200_000 for value in tokens),
        "over_500k": sum(value > 500_000 for value in tokens),
        "over_900k": sum(value > 900_000 for value in tokens),
        "over_1m": sum(value > 1_000_000 for value in tokens),
    }


def compatible_series_shape(vis_obj: dict[str, Any]) -> bool:
    x_data = vis_obj.get("x_data") or []
    y_data = vis_obj.get("y_data") or []
    if len(x_data) == 1 and y_data:
        return all(len(series) == len(x_data[0]) for series in y_data)
    if len(x_data) == len(y_data):
        return all(
            len(x_series) == len(y_data[index])
            for index, x_series in enumerate(x_data)
        )
    return False


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--pilot-clean", type=Path, required=True)
    parser.add_argument("--pilot-remaining", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    benchmark = read_jsonl(args.data / "viseval_full_2524.jsonl")
    inventory = read_json(args.data / "INVENTORY.json")
    reports = {
        condition: read_jsonl(args.data / f"prompt_audit_{condition}.jsonl")
        for condition in ("schema_only", "sample_rows", "full_data")
    }
    pilot = read_jsonl(args.pilot_clean) + read_jsonl(args.pilot_remaining)
    successful_pilot = [
        record
        for record in pilot
        if record.get("status") == "succeeded" and record.get("usage")
    ]
    mean_completion_tokens = round(
        sum(record["usage"].get("completion_tokens", 0) for record in successful_pilot)
        / len(successful_pilot)
    )

    query_groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for record in benchmark:
        query_groups[record["query"].strip().casefold()].append(record)
    duplicate_groups = [records for records in query_groups.values() if len(records) > 1]
    conflicting_groups = [
        records
        for records in duplicate_groups
        if len(
            {
                json.dumps(record["gold_semantics"]["vis_obj"], sort_keys=True)
                for record in records
            }
        )
        > 1
    ]
    shape_mismatches = [
        {
            "sample_id": record["sample_id"],
            "object_id": record["gold_semantics"]["object_id"],
            "chart": record["gold_semantics"]["vis_obj"].get("chart"),
            "x_lengths": [
                len(series)
                for series in record["gold_semantics"]["vis_obj"].get("x_data", [])
            ],
            "y_lengths": [
                len(series)
                for series in record["gold_semantics"]["vis_obj"].get("y_data", [])
            ],
        }
        for record in benchmark
        if not compatible_series_shape(record["gold_semantics"]["vis_obj"])
    ]

    prices = {
        "source": "https://api-docs.deepseek.com/quick_start/pricing",
        "verified_date": "2026-07-30",
        "model": "deepseek-v4-flash",
        "usd_per_million_input_cache_miss": 0.14,
        "usd_per_million_input_cache_hit": 0.0028,
        "usd_per_million_output": 0.28,
        "context_tokens": 1_000_000,
    }
    conditions = {
        name: condition_stats(records) for name, records in reports.items()
    }
    for stats in conditions.values():
        predicted_output = len(benchmark) * mean_completion_tokens
        stats["predicted_output_tokens_from_pilot_mean"] = predicted_output
        stats["estimated_cost_usd_all_cache_miss"] = round(
            stats["estimated_input_tokens_total"]
            / 1_000_000
            * prices["usd_per_million_input_cache_miss"]
            + predicted_output / 1_000_000 * prices["usd_per_million_output"],
            2,
        )

    audit = {
        "dataset": "VisEval",
        "source_commit": inventory["source_commit"],
        "official_scope": {
            "visualization_objects": inventory["official_visualization_objects"],
            "nl_vis_pairs": inventory["official_nl_vis_pairs"],
            "used_databases": inventory["used_databases"],
            "single_table_pairs": inventory["table_type_counts"]["single"],
            "multiple_table_pairs": inventory["table_type_counts"]["multiple"],
        },
        "prompt_token_estimation": {
            "method": "0.3 token per English character",
            "source": "https://api-docs.deepseek.com/quick_start/token_usage",
            "note": "Actual billing uses API-reported token counts.",
        },
        "deepseek_pricing": prices,
        "pilot_completion_token_basis": {
            "successful_runs": len(successful_pilot),
            "mean_completion_tokens": mean_completion_tokens,
        },
        "input_conditions": conditions,
        "data_quality_findings": {
            "query_meta_mismatches": inventory["query_meta_mismatches"],
            "duplicate_query_groups": len(duplicate_groups),
            "duplicate_records": sum(len(records) for records in duplicate_groups),
            "duplicate_groups_with_conflicting_gold": len(conflicting_groups),
            "conflicting_duplicate_examples": [
                [
                    {
                        "sample_id": record["sample_id"],
                        "object_id": record["gold_semantics"]["object_id"],
                        "query": record["query"],
                    }
                    for record in records
                ]
                for records in conflicting_groups
            ],
            "expected_series_shape_mismatches": shape_mismatches,
            "known_manual_risks": [
                "viseval-293 natural language says max wind speed while source SQL orders by max gust speed.",
                "viseval-4008 has 5 shared x values but one y series contains 6 values.",
            ],
        },
        "recommended_design": {
            "primary_full_benchmark_track": "sample_rows",
            "reason": [
                "Covers all 2,524 pairs with a fixed prompt contract.",
                "Maximum estimated prompt is below 6,200 tokens.",
                "Estimated total API cost is low enough for a complete run.",
            ],
            "official_system_track": "Give the evaluated NL2VIS system access to the complete referenced CSV files, as the official VisEval Agent interface supplies table paths.",
            "direct_llm_ablation_track": "Run schema_only vs sample_rows vs full_data only as a separately reported input-access experiment; do not merge denominators.",
            "full_data_warning": "17 prompts exceed the 1M context estimate, and the all-cache-miss estimated cost is above $50 because of a heavy table-size tail.",
            "reporting": [
                "Report single-table and multiple-table results separately.",
                "Report chart type and hardness strata.",
                "Separate execution validity, semantic legality, readability, and silent-error rates.",
                "Exclude or sensitivity-analyze known gold conflicts instead of silently treating them as correct.",
            ],
        },
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(audit, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(audit, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
