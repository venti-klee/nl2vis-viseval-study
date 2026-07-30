#!/usr/bin/env python3
from __future__ import annotations

import csv
import json
import shutil
from pathlib import Path


SITE = Path(__file__).resolve().parents[1]
SOURCE = SITE.parent / "nl2vis_direct_llm_defect_study_toolkit" / "nl2vis_defect_study"


def read_jsonl(path: Path) -> list[dict]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8-sig").splitlines()
        if line.strip()
    ]


def main() -> None:
    records = {
        row["sample_id"]: row
        for row in read_jsonl(SOURCE / "runs/deepseek_v4_flash_pilot20_clean.jsonl")
    }
    renders = {
        row["sample_id"]: row
        for row in read_jsonl(SOURCE / "runs/deepseek_v4_flash_pilot20_render_v2.jsonl")
    }
    schemas = {
        row["sample_id"]: row
        for row in read_jsonl(SOURCE / "runs/deepseek_v4_flash_pilot20_schema_v6.jsonl")
    }
    with (SOURCE / "data/pilot/pilot_20_deepseek.csv").open(
        "r", encoding="utf-8-sig", newline=""
    ) as handle:
        manifest = {row["sample_id"]: row for row in csv.DictReader(handle)}
    with (SOURCE / "runs/deepseek_v4_flash_pilot20_annotations.csv").open(
        "r", encoding="utf-8-sig", newline=""
    ) as handle:
        annotations = {row["sample_id"]: row for row in csv.DictReader(handle)}

    tag_map = {
        "viseval-293": ["代码执行/DSL或API使用错误", "可靠性/代码与文字解释矛盾"],
        "viseval-4019": ["输入理解/不可回答未识别", "数据定位/连接键或连接结构错误"],
        "robust-316-original": ["数据处理/重复计数", "数据处理/聚合错误"],
        "robust-316-variant": ["图表可读性/信息密度过高", "数据处理/时间排序错误"],
        "robust-1556-original": ["代码执行/DSL或API使用错误"],
        "robust-1556-variant": ["代码执行/DSL或API使用错误", "鲁棒性/改写不一致"],
        "nvbench2-test-608": ["数据处理/时间解析错误"],
        "nvbench2-test-647": ["可视编码/堆叠错误"],
        "text2vis-70": ["代码执行/DSL或API使用错误", "代码执行/运行时错误"],
        "text2vis-161": ["输入理解/不可回答边界判断偏差"],
        "text2vis-199": ["输入理解/关键约束遗漏", "代码执行/运行时错误", "可靠性/代码与文字解释矛盾"],
        "self-cn-02": ["数据处理/派生指标错误"],
    }

    chart_dir = SITE / "public/charts"
    chart_dir.mkdir(parents=True, exist_ok=True)
    source_charts = SOURCE / "runs/svg_v2"

    output = []
    for sample_id, row in records.items():
        prompt_row = manifest[sample_id]
        tables = json.loads(prompt_row["tables_json"])
        gold_semantics = json.loads(prompt_row.get("gold_semantics_json") or "{}")
        valid_interpretations = json.loads(
            prompt_row.get("valid_interpretations_json") or "[]"
        )
        dataset_name = row.get("dataset")
        reference_type = {
            "VisEval": "可执行参考答案",
            "Robustness-Pairs": "参考查询与语义编码",
            "nvBench-2.0": "合法解释候选",
            "Text2Vis": "期望分析答案",
            "Self-CN": "任务约束与歧义要求",
        }.get(dataset_name, "数据集参考语义")
        annotation = annotations[sample_id]
        parsed = row.get("parsed_output") or {}
        render = renders.get(sample_id, {})
        schema = schemas.get(sample_id, {})
        source_chart = source_charts / f"{sample_id}.svg"
        chart_path = None
        if source_chart.exists():
            shutil.copy2(source_chart, chart_dir / source_chart.name)
            chart_path = f"/charts/{source_chart.name}"
        output.append(
            {
                "id": sample_id,
                "dataset": dataset_name,
                "stratum": row.get("stratum"),
                "language": prompt_row.get("language"),
                "query": prompt_row.get("query"),
                "model": row.get("model"),
                "provider": row.get("provider"),
                "latency": round(float(row.get("latency_seconds") or 0), 2),
                "tokens": (row.get("usage") or {}).get("total_tokens"),
                "answerable": parsed.get("answerable"),
                "reasonUnanswerable": parsed.get("reason_unanswerable"),
                "analysisPlan": parsed.get("analysis_plan"),
                "spec": parsed.get("spec"),
                "schemaPass": schema.get("schema_pass"),
                "schemaError": schema.get("schema_error"),
                "compilePass": render.get("compile_pass"),
                "renderPass": render.get("render_pass"),
                "nonemptyRender": render.get("nonempty_render"),
                "renderError": render.get("error"),
                "chartPath": chart_path,
                "qualityStatus": annotation.get("quality_status"),
                "severity": annotation.get("severity"),
                "silentError": annotation.get("silent_error") == "true",
                "primaryError": annotation.get("primary_error"),
                "review": annotation.get("notes"),
                "tags": tag_map.get(sample_id, []),
                "referenceType": reference_type,
                "goldSemantics": gold_semantics,
                "validInterpretations": valid_interpretations,
                "tables": [
                    {
                        "name": table.get("name"),
                        "rowCount": table.get("row_count"),
                        "columns": table.get("columns", []),
                        "sampleRows": table.get("sample_rows", [])[:5],
                    }
                    for table in tables
                ],
            }
        )

    destination = SITE / "app/data/results.json"
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(
        json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"prepared {len(output)} records")


if __name__ == "__main__":
    main()
