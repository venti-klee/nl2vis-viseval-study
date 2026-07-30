#!/usr/bin/env python3
"""Validate generated Vega-Lite specs against an official local JSON schema."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import jsonschema


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--schema", type=Path, required=True)
    args = parser.parse_args()

    root_schema = json.loads(args.schema.read_text(encoding="utf-8"))
    validator_class = jsonschema.validators.validator_for(root_schema)
    validator = validator_class(root_schema)

    results = []
    with args.input.open("r", encoding="utf-8-sig") as handle:
        for line in handle:
            record = json.loads(line)
            parsed = record.get("parsed_output")
            spec = parsed.get("spec") if isinstance(parsed, dict) else None
            result = {
                "run_id": record.get("run_id"),
                "sample_id": record.get("sample_id"),
                "answerable": parsed.get("answerable") if isinstance(parsed, dict) else None,
                "schema_pass": None,
                "schema_error": None,
            }
            if spec is not None:
                try:
                    validator.validate(spec)
                    result["schema_pass"] = True
                except jsonschema.ValidationError as exc:
                    result["schema_pass"] = False
                    path = "/".join(str(item) for item in exc.absolute_path)
                    result["schema_error"] = f"{path}: {exc.message}"
            results.append(result)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8") as handle:
        for result in results:
            handle.write(json.dumps(result, ensure_ascii=False) + "\n")
    passed = sum(item["schema_pass"] is True for item in results)
    failed = sum(item["schema_pass"] is False for item in results)
    skipped = sum(item["schema_pass"] is None for item in results)
    print(f"schema通过={passed}，失败={failed}，不可回答/无spec={skipped}")


if __name__ == "__main__":
    main()
