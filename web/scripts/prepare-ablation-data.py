#!/usr/bin/env python3
from __future__ import annotations

import csv
import json
import shutil
from pathlib import Path


SITE = Path(__file__).resolve().parents[1]
SOURCE = SITE.parent / "nl2vis_direct_llm_defect_study_toolkit" / "nl2vis_defect_study"
RUNS = SOURCE / "runs"

CONDITIONS = {
    "schema_only": {
        "label": "仅提供表信息",
        "result": RUNS / "deepseek_v4_flash_ablation_schema_only_15.jsonl",
        "schema": RUNS / "ablation_schema_check.jsonl",
        "render": RUNS / "ablation_schema_render.jsonl",
        "svg": RUNS / "svg_ablation_schema_only",
    },
    "full_data": {
        "label": "完整数据上传",
        "result": RUNS / "deepseek_v4_flash_ablation_full_data_15.jsonl",
        "schema": RUNS / "ablation_full_check.jsonl",
        "render": RUNS / "ablation_full_render.jsonl",
        "svg": RUNS / "svg_ablation_full_data",
    },
    "summary_full_data": {
        "label": "表信息总结 + 完整数据",
        "result": RUNS / "deepseek_v4_flash_ablation_summary_full_data_15.jsonl",
        "schema": RUNS / "ablation_summary_full_check.jsonl",
        "render": RUNS / "ablation_summary_full_render.jsonl",
        "svg": RUNS / "svg_ablation_summary_full_data",
    },
}


def read_jsonl(path: Path) -> list[dict]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8-sig").splitlines()
        if line.strip()
    ]


def index(path: Path) -> dict[str, dict]:
    return {row["sample_id"]: row for row in read_jsonl(path)}


def condition_record(
    sample_id: str,
    condition: str,
    config: dict,
    chart_root: Path,
) -> dict:
    result = index(config["result"])[sample_id]
    schema = index(config["schema"])[sample_id]
    render = index(config["render"])[sample_id]
    parsed = result.get("parsed_output") or {}
    source_chart = config["svg"] / f"{sample_id}.svg"
    chart_path = None
    if source_chart.exists():
        target_dir = chart_root / condition
        target_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source_chart, target_dir / source_chart.name)
        chart_path = f"/charts/ablation/{condition}/{source_chart.name}"

    strict_pass = all(
        (
            schema.get("schema_pass") is True,
            render.get("compile_pass") is True,
            render.get("render_pass") is True,
            render.get("nonempty_render") is True,
        )
    )
    if parsed.get("answerable") is False:
        automated_status = "refused"
    elif strict_pass:
        automated_status = "strict_pass"
    else:
        automated_status = "failed"

    return {
        "condition": condition,
        "label": config["label"],
        "runId": result.get("run_id"),
        "responseId": result.get("response_id"),
        "responseModel": result.get("response_model"),
        "systemFingerprint": result.get("system_fingerprint"),
        "finishReason": result.get("finish_reason"),
        "status": result.get("status"),
        "parsePass": result.get("parsed_output") is not None,
        "parseError": result.get("parse_error"),
        "answerable": parsed.get("answerable"),
        "reasonUnanswerable": parsed.get("reason_unanswerable"),
        "spec": parsed.get("spec"),
        "analysisPlan": parsed.get("analysis_plan"),
        "promptChars": result.get("prompt_chars"),
        "fullDataRows": result.get("full_data_rows"),
        "fullDataBytes": result.get("full_data_bytes"),
        "latency": round(float(result.get("latency_seconds") or 0), 2),
        "tokens": (result.get("usage") or {}).get("total_tokens"),
        "schemaPass": schema.get("schema_pass"),
        "schemaError": schema.get("schema_error"),
        "compilePass": render.get("compile_pass"),
        "renderPass": render.get("render_pass"),
        "nonemptyRender": render.get("nonempty_render"),
        "renderError": render.get("error"),
        "chartPath": chart_path,
        "automatedStatus": automated_status,
    }


def main() -> None:
    manifest_path = SOURCE / "data/pilot/pilot_15_input_ablation.csv"
    with manifest_path.open("r", encoding="utf-8-sig", newline="") as handle:
        manifest = list(csv.DictReader(handle))

    chart_root = SITE / "public/charts/ablation"
    pairs = []
    for row in manifest:
        sample_id = row["sample_id"]
        schema_only = condition_record(
            sample_id, "schema_only", CONDITIONS["schema_only"], chart_root
        )
        full_data = condition_record(
            sample_id, "full_data", CONDITIONS["full_data"], chart_root
        )
        summary_full_data = condition_record(
            sample_id,
            "summary_full_data",
            CONDITIONS["summary_full_data"],
            chart_root,
        )
        statuses = {
            schema_only["automatedStatus"],
            full_data["automatedStatus"],
            summary_full_data["automatedStatus"],
        }
        pairs.append(
            {
                "id": sample_id,
                "dataset": row["dataset"],
                "stratum": row["stratum"],
                "language": row["language"],
                "query": row["query"],
                "model": schema_only["responseModel"] or "deepseek-v4-flash",
                "schemaOnly": schema_only,
                "fullData": full_data,
                "summaryFullData": summary_full_data,
                "changedAnswerability": (
                    schema_only["answerable"] != full_data["answerable"]
                ),
                "changedAutomatedStatus": len(statuses) > 1,
                "humanReview": "",
            }
        )

    summary = {}
    for key, field in (
        ("schemaOnly", "schema_only"),
        ("fullData", "full_data"),
        ("summaryFullData", "summary_full_data"),
    ):
        values = [pair[key] for pair in pairs]
        summary[field] = {
            "calls": len(values),
            "apiSuccess": sum(value["status"] == "succeeded" for value in values),
            "parsePass": sum(value["parsePass"] is True for value in values),
            "schemaPass": sum(value["schemaPass"] is True for value in values),
            "compilePass": sum(value["compilePass"] is True for value in values),
            "renderPass": sum(value["renderPass"] is True for value in values),
            "strictPass": sum(
                value["automatedStatus"] == "strict_pass" for value in values
            ),
            "refused": sum(value["answerable"] is False for value in values),
            "tokens": sum(int(value["tokens"] or 0) for value in values),
        }

    output = {
        "experiment": {
            "title": "仅表信息 vs 完整数据 vs 表信息总结+完整数据",
            "model": "deepseek-v4-flash",
            "temperature": 0,
            "pairs": len(pairs),
            "calls": len(pairs) * 3,
            "excluded": 5,
            "humanReviewStatus": "pending",
        },
        "summary": summary,
        "pairs": pairs,
    }
    destination = SITE / "app/data/ablation.json"
    destination.write_text(
        json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"prepared {len(pairs)} paired cases")


if __name__ == "__main__":
    main()
