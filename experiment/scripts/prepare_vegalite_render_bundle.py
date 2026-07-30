#!/usr/bin/env python3
"""Bind each generated spec to its full local CSV data for offline rendering."""

from __future__ import annotations

import argparse
import copy
import csv
import json
from pathlib import Path


def read_csv(path: Path, columns: list[dict[str, str]]) -> list[dict[str, object]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    types = {column["name"]: column.get("type") for column in columns}
    converted: list[dict[str, object]] = []
    for row in rows:
        result: dict[str, object] = {}
        for field, value in row.items():
            if value == "":
                result[field] = None
            elif types.get(field) == "quantitative":
                try:
                    number = float(value)
                    result[field] = int(number) if number.is_integer() else number
                except ValueError:
                    result[field] = value
            else:
                result[field] = value
        converted.append(result)
    return converted


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    with args.manifest.open("r", encoding="utf-8-sig", newline="") as handle:
        manifest = {row["sample_id"]: row for row in csv.DictReader(handle)}
    project_root = args.manifest.parents[2]

    bundle = []
    with args.input.open("r", encoding="utf-8-sig") as handle:
        for line in handle:
            record = json.loads(line)
            parsed = record["parsed_output"]
            spec = parsed.get("spec") if isinstance(parsed, dict) else None
            if spec is None:
                bundle.append({"sample_id": record["sample_id"], "spec": None})
                continue
            tables = json.loads(manifest[record["sample_id"]]["tables_json"])
            datasets: dict[str, list[dict[str, str]]] = {}
            for table in tables:
                table_path = project_root / table["path"]
                datasets[table["name"]] = read_csv(table_path, table.get("columns", []))
            datasets["source"] = datasets[tables[0]["name"]]
            bound_spec = copy.deepcopy(spec)
            bound_spec["datasets"] = datasets
            bundle.append({"sample_id": record["sample_id"], "spec": bound_spec})

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(bundle, ensure_ascii=False), encoding="utf-8"
    )
    print(f"已准备 {len(bundle)} 条离线渲染输入")


if __name__ == "__main__":
    main()
