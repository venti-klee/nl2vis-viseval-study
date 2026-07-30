#!/usr/bin/env python3
"""Build a concise, auditable final metric report for the full VisEval run."""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter
from pathlib import Path


def jsonl_map(path: Path) -> dict[str, dict]:
    return {
        item["sample_id"]: item
        for item in (
            json.loads(line)
            for line in path.read_text(encoding="utf-8-sig").splitlines()
            if line.strip()
        )
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--run-summary", type=Path, required=True)
    parser.add_argument("--technical-summary", type=Path, required=True)
    parser.add_argument("--schema", type=Path, required=True)
    parser.add_argument("--render", type=Path, required=True)
    parser.add_argument("--semantic", type=Path, required=True)
    parser.add_argument("--preflight", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    with args.manifest.open("r", encoding="utf-8-sig", newline="") as handle:
        manifest = {row["sample_id"]: row for row in csv.DictReader(handle)}
    run_summary = json.loads(args.run_summary.read_text(encoding="utf-8"))
    technical_summary = json.loads(args.technical_summary.read_text(encoding="utf-8"))
    schema = jsonl_map(args.schema)
    render = jsonl_map(args.render)
    semantic = jsonl_map(args.semantic)
    preflight = jsonl_map(args.preflight)

    cross = Counter()
    order_states = Counter()
    nonrisk_total = 0
    nonrisk_legality = 0
    for sample_id in manifest:
        schema_item = schema[sample_id]
        render_item = render[sample_id]
        semantic_item = semantic[sample_id]
        strict_technical = (
            schema_item["schema_pass"] is True
            and render_item["compile_pass"] is True
            and render_item["render_pass"] is True
            and render_item["nonempty_render"] is True
        )
        warning_free_technical = strict_technical and not (
            render_item.get("warnings") or []
        )
        rendered_nonempty = (
            render_item["render_pass"] is True
            and render_item["nonempty_render"] is True
        )
        legality = semantic_item["legality_pass"] is True
        if rendered_nonempty and not legality:
            cross["rendered_nonempty_but_legality_failed"] += 1
        if strict_technical and not legality:
            cross["strict_technical_but_legality_failed"] += 1
        if warning_free_technical and not legality:
            cross["warning_free_technical_but_legality_failed"] += 1
        if legality:
            cross["legality_pass"] += 1
        order_states[str(semantic_item["order_pass"])] += 1
        if not semantic_item["benchmark_risk"]:
            nonrisk_total += 1
            nonrisk_legality += int(legality)

    preflight_counts = Counter()
    for item in preflight.values():
        for error in item.get("errors") or []:
            preflight_counts[error.split(":", 1)[0]] += 1

    report = {
        "experiment": {
            "dataset": "VisEval official full benchmark",
            "nl_vis_pairs": len(manifest),
            "input_condition": "schema + first 10 rows per referenced table",
            "model": "deepseek-v4-flash",
            "repetitions": 1,
        },
        "output_states": run_summary["state_counts"],
        "execution": technical_summary["totals"],
        "semantic_legality": {
            "legality_pass": cross["legality_pass"],
            "legality_rate_all_2524": round(cross["legality_pass"] / len(manifest), 6),
            "known_benchmark_risk_cases": len(manifest) - nonrisk_total,
            "legality_pass_excluding_known_risks": nonrisk_legality,
            "denominator_excluding_known_risks": nonrisk_total,
            "rate_excluding_known_risks": round(nonrisk_legality / nonrisk_total, 6),
            "order_result_states": dict(order_states),
            "method_note": (
                "Official VisEval chart_check and data_check are reused. "
                "Order uses a documented Vega visible-mark screen-order adapter."
            ),
        },
        "silent_error_candidates": dict(cross),
        "static_preflight_errors": dict(preflight_counts),
        "rates": {
            "spec_generated_all": round(
                run_summary["state_counts"]["spec_generated"] / len(manifest), 6
            ),
            "strict_technical_all": round(
                technical_summary["totals"]["strict_technical_pass"] / len(manifest),
                6,
            ),
            "warning_free_technical_all": round(
                technical_summary["totals"]["warning_free_technical_pass"]
                / len(manifest),
                6,
            ),
            "rendered_nonempty_all": round(
                technical_summary["totals"]["nonempty_pass"] / len(manifest), 6
            ),
        },
        "cost_and_latency": {
            "usage": run_summary["usage"],
            "estimated_cost_usd": run_summary[
                "estimated_cost_usd_at_documented_2026_07_30_rates"
            ],
            "latency_seconds": run_summary["latency_seconds"],
        },
        "incident_disclosure": {
            "duplicate_api_calls": 1499,
            "malformed_concurrent_append_lines": 1,
            "final_metric_file_unique_keys": len(manifest),
            "retention_rule": "earliest started_at_unix per sample_id/repetition",
            "duplicate_calls_excluded_from_metrics": True,
        },
    }
    args.output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
