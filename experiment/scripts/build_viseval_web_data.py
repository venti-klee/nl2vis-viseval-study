#!/usr/bin/env python3
"""Build browser-ready full VisEval records without raw prompts or CSV contents."""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path


def load_jsonl(path: Path) -> dict[str, dict]:
    return {
        item["sample_id"]: item
        for item in (
            json.loads(line)
            for line in path.read_text(encoding="utf-8-sig").splitlines()
            if line.strip()
        )
    }


def output_state(run: dict) -> str:
    if run.get("status") != "succeeded":
        return "api_failed"
    parsed = run.get("parsed_output")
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
    parser.add_argument("--schema", type=Path, required=True)
    parser.add_argument("--render", type=Path, required=True)
    parser.add_argument("--semantic", type=Path, required=True)
    parser.add_argument("--final-report", type=Path, required=True)
    parser.add_argument("--technical-summary", type=Path, required=True)
    parser.add_argument("--semantic-summary", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    with args.manifest.open("r", encoding="utf-8-sig", newline="") as handle:
        manifest = {row["sample_id"]: row for row in csv.DictReader(handle)}
    runs = load_jsonl(args.run)
    schemas = load_jsonl(args.schema)
    renders = load_jsonl(args.render)
    semantics = load_jsonl(args.semantic)

    cases = []
    for sample_id, row in manifest.items():
        run = runs[sample_id]
        parsed = run.get("parsed_output")
        parsed = parsed if isinstance(parsed, dict) else {}
        gold = json.loads(row["gold_semantics_json"])
        schema = schemas[sample_id]
        render = renders[sample_id]
        semantic = semantics[sample_id]
        cases.append(
            {
                "id": sample_id,
                "query": row["query"],
                "stratum": row["stratum"],
                "chartType": gold["chart_type"],
                "hardness": gold["hardness"],
                "outputState": output_state(run),
                "latency": run.get("latency_seconds"),
                "tokens": (run.get("usage") or {}).get("total_tokens"),
                "answerable": parsed.get("answerable"),
                "reasonUnanswerable": parsed.get("reason_unanswerable") or "",
                "parseError": run.get("parse_error"),
                "analysisPlan": parsed.get("analysis_plan"),
                "spec": parsed.get("spec"),
                "schemaPass": schema.get("schema_pass"),
                "schemaError": schema.get("schema_error"),
                "compilePass": render.get("compile_pass"),
                "renderPass": render.get("render_pass"),
                "nonemptyRender": render.get("nonempty_render"),
                "renderError": render.get("error"),
                "warnings": render.get("warnings") or [],
                "chartPath": (
                    f"/charts/viseval-full/{sample_id}.svg"
                    if render.get("render_pass") is True
                    else None
                ),
                "predictedChartType": semantic.get("predicted_chart_type"),
                "chartTypePass": semantic.get("chart_type_pass"),
                "dataPass": semantic.get("data_pass"),
                "dataRationale": semantic.get("data_rationale"),
                "orderPass": semantic.get("order_pass"),
                "orderRationale": semantic.get("order_rationale"),
                "legalityPass": semantic.get("legality_pass"),
                "benchmarkRisk": semantic.get("benchmark_risk"),
                "gold": {
                    "sql": gold["source_sql"],
                    "vql": gold["source_vql"],
                    "chartType": gold["chart_type"],
                    "sort": gold["vis_obj"].get("sort"),
                    "xName": gold["vis_obj"].get("x_name"),
                    "yName": gold["vis_obj"].get("y_name"),
                    "xData": gold["vis_obj"].get("x_data"),
                    "yData": gold["vis_obj"].get("y_data"),
                    "classify": gold["vis_obj"].get("classify"),
                },
            }
        )

    payload = {
        "metadata": {
            "dataset": "VisEval",
            "sourceCommit": "e31f904bce65b029d2b5fa0edb3be786a73a5452",
            "model": "deepseek-v4-flash",
            "inputCondition": "schema + first 10 rows per referenced table",
            "total": len(cases),
            "generatedAt": "2026-07-30",
        },
        "finalReport": json.loads(args.final_report.read_text(encoding="utf-8")),
        "technicalSummary": json.loads(
            args.technical_summary.read_text(encoding="utf-8")
        ),
        "semanticSummary": json.loads(
            args.semantic_summary.read_text(encoding="utf-8")
        ),
        "cases": cases,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )
    print(f"cases={len(cases)}, bytes={args.output.stat().st_size}")


if __name__ == "__main__":
    main()
