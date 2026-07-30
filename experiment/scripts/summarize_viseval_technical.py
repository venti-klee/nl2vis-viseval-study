#!/usr/bin/env python3
"""Merge schema, compile, render, and deterministic preflight evidence."""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path


def load_jsonl(path: Path, key: str = "sample_id") -> dict[str, dict]:
    result = {}
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        if line.strip():
            item = json.loads(line)
            result[item[key]] = item
    return result


def warning_category(message: str) -> str:
    text = message.lower()
    if "ignoring an invalid transform" in text:
        return "ignored_invalid_transform"
    if "invalid aggregation operator" in text or "invalid field type" in text:
        return "invalid_aggregation"
    if "infinite extent" in text:
        return "empty_or_invalid_encoded_extent"
    if "stacking is applied" in text:
        return "invalid_or_questionable_stacking"
    if "incompatible" in text and "dropped" in text:
        return "encoding_dropped"
    if "ancestor parsed field" in text:
        return "conflicting_field_parse"
    if message.startswith("ERROR:"):
        return "runtime_logged_error"
    return "other_warning"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--schema", type=Path, required=True)
    parser.add_argument("--render", type=Path, required=True)
    parser.add_argument("--preflight", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    with args.manifest.open("r", encoding="utf-8-sig", newline="") as handle:
        manifest = {row["sample_id"]: row for row in csv.DictReader(handle)}
    schema = load_jsonl(args.schema)
    render = load_jsonl(args.render)
    preflight = load_jsonl(args.preflight)

    totals = Counter()
    warning_categories = Counter()
    preflight_errors = Counter()
    strata: dict[str, Counter] = defaultdict(Counter)
    charts: dict[str, Counter] = defaultdict(Counter)
    hardness: dict[str, Counter] = defaultdict(Counter)

    for sample_id, row in manifest.items():
        gold = json.loads(row["gold_semantics_json"])
        schema_item = schema[sample_id]
        render_item = render[sample_id]
        preflight_item = preflight[sample_id]
        has_spec = render_item["compile_pass"] is not None
        if has_spec:
            totals["specs"] += 1
        if schema_item["schema_pass"] is True:
            totals["schema_pass"] += 1
        elif schema_item["schema_pass"] is False:
            totals["schema_fail"] += 1
        if render_item["compile_pass"] is True:
            totals["compile_pass"] += 1
        elif render_item["compile_pass"] is False:
            totals["compile_fail"] += 1
        if render_item["render_pass"] is True:
            totals["render_pass"] += 1
        elif render_item["render_pass"] is False:
            totals["render_fail"] += 1
        if render_item["nonempty_render"] is True:
            totals["nonempty_pass"] += 1
        elif render_item["nonempty_render"] is False:
            totals["nonempty_fail"] += 1

        warnings = render_item.get("warnings") or []
        if warnings:
            totals["warning_cases"] += 1
            if render_item["render_pass"] is True:
                totals["rendered_with_warning_cases"] += 1
            for warning in warnings:
                warning_categories[warning_category(warning)] += 1
        for error in preflight_item.get("errors") or []:
            preflight_errors[error.split(":", 1)[0]] += 1

        strict_technical_pass = (
            schema_item["schema_pass"] is True
            and render_item["compile_pass"] is True
            and render_item["render_pass"] is True
            and render_item["nonempty_render"] is True
        )
        warning_free_technical_pass = strict_technical_pass and not warnings
        if strict_technical_pass:
            totals["strict_technical_pass"] += 1
        if warning_free_technical_pass:
            totals["warning_free_technical_pass"] += 1

        for bucket in (
            strata[row["stratum"]],
            charts[gold["chart_type"]],
            hardness[gold["hardness"]],
        ):
            bucket["total"] += 1
            bucket["specs"] += int(has_spec)
            bucket["schema_pass"] += int(schema_item["schema_pass"] is True)
            bucket["render_pass"] += int(render_item["render_pass"] is True)
            bucket["nonempty_pass"] += int(render_item["nonempty_render"] is True)
            bucket["strict_technical_pass"] += int(strict_technical_pass)
            bucket["warning_free_technical_pass"] += int(warning_free_technical_pass)

    summary = {
        "denominator": len(manifest),
        "totals": dict(totals),
        "definitions": {
            "strict_technical_pass": "schema=true AND compile=true AND render=true AND nonempty=true",
            "warning_free_technical_pass": "strict_technical_pass AND no captured compiler/runtime warning",
            "rendered_with_warning_cases": "render=true but compiler/runtime emitted warnings; semantic correctness is not established",
        },
        "warning_message_categories": dict(warning_categories.most_common()),
        "preflight_error_categories": dict(preflight_errors.most_common()),
        "by_table_stratum": {key: dict(value) for key, value in sorted(strata.items())},
        "by_chart_type": {key: dict(value) for key, value in sorted(charts.items())},
        "by_hardness": {key: dict(value) for key, value in sorted(hardness.items())},
    }
    args.output.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
