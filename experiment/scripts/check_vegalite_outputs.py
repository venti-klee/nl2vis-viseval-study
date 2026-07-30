#!/usr/bin/env python3
"""Run deterministic preflight checks on direct Vega-Lite JSONL outputs.

This script intentionally does not claim semantic correctness. Full validation still
requires the official Vega-Lite schema, compilation, rendering, and human review.
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Any, Iterable


EXPECTED_SCHEMA = "https://vega.github.io/schema/vega-lite/v6.json"


def walk(value: Any) -> Iterable[dict[str, Any]]:
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from walk(child)
    elif isinstance(value, list):
        for child in value:
            yield from walk(child)


def manifest_fields(row: dict[str, str]) -> set[str]:
    fields: set[str] = set()
    for table in json.loads(row["tables_json"]):
        for column in table.get("columns", []):
            if isinstance(column, str):
                fields.add(column)
            elif isinstance(column, dict):
                name = column.get("name") or column.get("field")
                if name:
                    fields.add(str(name))
        for sample in table.get("sample_rows", []):
            if isinstance(sample, dict):
                fields.update(str(key) for key in sample)
    return fields


def derived_fields(spec: dict[str, Any]) -> set[str]:
    result: set[str] = set()
    for node in walk(spec.get("transform", [])):
        alias = node.get("as")
        if isinstance(alias, str):
            result.add(alias)
        elif isinstance(alias, list):
            result.update(str(item) for item in alias)
    return result


def check_record(record: dict[str, Any], fields: set[str]) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []
    output = record.get("parsed_output")
    if not isinstance(output, dict):
        errors.append("E5_JSON: parsed_output不是对象")
        return {"errors": errors, "warnings": warnings}

    answerable = output.get("answerable")
    spec = output.get("spec")
    if answerable is False:
        if spec is not None:
            errors.append("E0_INCOMPLETE: answerable=false时spec必须为null")
        if not output.get("reason_unanswerable"):
            errors.append("E1_UNANSWERABLE: 缺少拒绝原因")
        return {"errors": errors, "warnings": warnings}
    if answerable is not True:
        errors.append("E0_INCOMPLETE: answerable必须是布尔值")
    if not isinstance(spec, dict):
        errors.append("E0_INCOMPLETE: 缺少Vega-Lite spec")
        return {"errors": errors, "warnings": warnings}

    if spec.get("$schema") != EXPECTED_SCHEMA:
        errors.append("E5_SCHEMA_VERSION: 未使用固定Vega-Lite v6 schema")
    if spec.get("data") != {"name": "source"}:
        errors.append("E5_DATA_BINDING: data必须严格等于{'name':'source'}")

    allowed = fields | derived_fields(spec)
    references = {
        str(node["field"])
        for node in walk(spec)
        if isinstance(node.get("field"), str)
        and node["field"] not in {"*", "datum"}
    }
    unknown = sorted(references - allowed)
    if unknown:
        errors.append("E2_COLUMN_HALLUCINATION: " + ", ".join(unknown))

    if "mark" not in spec and not any(
        key in spec for key in ("layer", "hconcat", "vconcat", "concat", "facet", "repeat")
    ):
        errors.append("E5_SCHEMA: 缺少mark或组合视图")
    if not output.get("analysis_plan"):
        errors.append("E0_INCOMPLETE: 缺少analysis_plan")
    if not output.get("analysis_plan", {}).get("assumptions"):
        warnings.append("assumptions为空；歧义样本需人工判断是否遗漏关键假设")
    return {"errors": errors, "warnings": warnings}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    with args.manifest.open("r", encoding="utf-8-sig", newline="") as handle:
        manifest = {row["sample_id"]: row for row in csv.DictReader(handle)}

    args.output.parent.mkdir(parents=True, exist_ok=True)
    checked = 0
    with args.input.open("r", encoding="utf-8-sig") as source, args.output.open(
        "w", encoding="utf-8"
    ) as target:
        for line in source:
            if not line.strip():
                continue
            record = json.loads(line)
            sample_id = record["sample_id"]
            result = check_record(record, manifest_fields(manifest[sample_id]))
            target.write(
                json.dumps(
                    {
                        "run_id": record.get("run_id"),
                        "sample_id": sample_id,
                        "repetition": record.get("repetition"),
                        **result,
                    },
                    ensure_ascii=False,
                )
                + "\n"
            )
            checked += 1
    print(f"已检查 {checked} 条；这是预检，不替代官方schema、编译、渲染和语义复核")


if __name__ == "__main__":
    main()
