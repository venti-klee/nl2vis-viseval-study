#!/usr/bin/env python3
"""Build a self-contained NL2VIS system evaluation bundle.

The export deliberately separates blind system inputs, evaluator-only references,
and prior DeepSeek baseline outputs so reference answers cannot leak into generation.
"""

from __future__ import annotations

import csv
import hashlib
import json
import shutil
import statistics
import zipfile
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any, Iterable


BUNDLE_NAME = f"nl2vis_system_eval_bundle_v1_{date.today():%Y%m%d}"


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def write_jsonl(path: Path, records: Iterable[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        for record in records:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")


def write_text(path: Path, value: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value.strip() + "\n", encoding="utf-8")


def normalize_table(table: dict[str, Any]) -> dict[str, Any]:
    return {
        "name": table["name"],
        "file": f"tables/{Path(table['path']).name}",
        "row_count": table.get("row_count"),
        "columns": table.get("columns", []),
    }


def parse_number(value: str) -> float | None:
    text = value.strip()
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def summarize_table(csv_path: Path, table: dict[str, Any]) -> dict[str, Any]:
    with csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    summaries: list[dict[str, Any]] = []
    for column in table.get("columns", []):
        name = column["name"]
        declared_type = column.get("type", "unknown")
        values = [str(row.get(name, "")) for row in rows]
        nonempty = [value for value in values if value.strip()]
        counts = Counter(nonempty)
        item: dict[str, Any] = {
            "name": name,
            "declared_type": declared_type,
            "non_null_count": len(nonempty),
            "null_count": len(values) - len(nonempty),
            "distinct_count": len(counts),
            "potential_key": bool(nonempty) and len(nonempty) == len(values) == len(counts),
            "sample_values": list(dict.fromkeys(nonempty))[:5],
        }
        numeric_values = [parsed for value in nonempty if (parsed := parse_number(value)) is not None]
        if declared_type == "quantitative" and numeric_values:
            item["numeric"] = {
                "min": min(numeric_values),
                "max": max(numeric_values),
                "mean": statistics.fmean(numeric_values),
            }
        elif declared_type == "temporal" and nonempty:
            item["temporal_lexical_range"] = {
                "min": min(nonempty),
                "max": max(nonempty),
            }
        elif counts:
            item["top_values"] = [
                {"value": value, "count": count}
                for value, count in counts.most_common(5)
            ]
        summaries.append(item)
    return {
        "name": table["name"],
        "file": f"tables/{csv_path.name}",
        "row_count": len(rows),
        "columns": summaries,
        "summary_method": "deterministic-v1",
    }


def write_csv(path: Path, fieldnames: list[str], rows: Iterable[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, quoting=csv.QUOTE_MINIMAL)
        writer.writeheader()
        writer.writerows(rows)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> None:
    toolkit_root = Path(__file__).resolve().parents[1]
    workspace = toolkit_root.parents[1]
    workbench = workspace / "nl2vis-results-workbench"
    output = workspace / BUNDLE_NAME
    archive = workspace / f"{BUNDLE_NAME}.zip"
    if output.exists() or archive.exists():
        raise FileExistsError(
            f"Refusing to overwrite existing export: {output} or {archive}"
        )

    output.mkdir(parents=True)
    pilot_path = toolkit_root / "data/pilot/pilot_40.csv"
    with pilot_path.open("r", encoding="utf-8-sig", newline="") as handle:
        raw_cases = list(csv.DictReader(handle))

    results = read_json(workbench / "app/data/results.json")
    ablation = read_json(workbench / "app/data/ablation.json")
    oracles = read_json(workbench / "app/data/reference-oracles.json")
    evaluated_ids = {record["id"] for record in results}
    ablation_ids = {record["id"] for record in ablation["pairs"]}
    table_source = toolkit_root / "data/pilot/tables"

    table_names: set[str] = set()
    blind_records: list[dict[str, Any]] = []
    gold_records: list[dict[str, Any]] = []
    metadata_rows: list[dict[str, Any]] = []
    source_by_id: dict[str, dict[str, Any]] = {}

    for row in raw_cases:
        sample_id = row["sample_id"]
        tables = json.loads(row["tables_json"])
        normalized_tables = [normalize_table(table) for table in tables]
        for table in normalized_tables:
            table_names.add(Path(table["file"]).name)
        blind = {
            "sample_id": sample_id,
            "dataset": row["dataset"],
            "split": row["split"],
            "stratum": row["stratum"],
            "language": row["language"],
            "query": row["query"],
            "tables": normalized_tables,
        }
        answerability_expected = (
            row["answerable"].strip().lower() == "true"
            if row["answerable"].strip()
            else None
        )
        gold = {
            "sample_id": sample_id,
            "dataset": row["dataset"],
            "query": row["query"],
            "gold_semantics": json.loads(row["gold_semantics_json"] or "{}"),
            "valid_interpretations": json.loads(
                row["valid_interpretations_json"] or "[]"
            ),
            "answerable": answerability_expected,
            "reference_policy": "evaluator_only_do_not_send_to_system",
        }
        blind_records.append(blind)
        gold_records.append(gold)
        source_by_id[sample_id] = {"raw": row, "tables": tables, "blind": blind}
        metadata_rows.append(
            {
                "sample_id": sample_id,
                "dataset": row["dataset"],
                "split": row["split"],
                "stratum": row["stratum"],
                "language": row["language"],
                "answerable": row["answerable"],
                "perturbation_group_id": row["perturbation_group_id"],
                "ambiguity_group_id": row["ambiguity_group_id"],
                "source_version": row["source_version"],
                "in_evaluated_20": sample_id in evaluated_ids,
                "in_ablation_15": sample_id in ablation_ids,
            }
        )

    (output / "inputs/tables").mkdir(parents=True, exist_ok=True)
    for name in sorted(table_names):
        shutil.copy2(table_source / name, output / "inputs/tables" / name)

    write_jsonl(output / "inputs/discovery_40.jsonl", blind_records)
    write_jsonl(
        output / "inputs/evaluated_20.jsonl",
        [record for record in blind_records if record["sample_id"] in evaluated_ids],
    )
    write_jsonl(
        output / "inputs/ablation_15.jsonl",
        [record for record in blind_records if record["sample_id"] in ablation_ids],
    )
    write_csv(
        output / "inputs/discovery_40.csv",
        ["sample_id", "dataset", "stratum", "language", "query", "tables_json"],
        [
            {
                "sample_id": record["sample_id"],
                "dataset": record["dataset"],
                "stratum": record["stratum"],
                "language": record["language"],
                "query": record["query"],
                "tables_json": json.dumps(record["tables"], ensure_ascii=False),
            }
            for record in blind_records
        ],
    )

    condition_records: list[dict[str, Any]] = []
    for sample_id in sorted(ablation_ids):
        source = source_by_id[sample_id]
        table_contexts = []
        for raw_table, normalized_table in zip(
            source["tables"], source["blind"]["tables"], strict=True
        ):
            csv_path = table_source / Path(raw_table["path"]).name
            table_contexts.append(
                {
                    "schema": normalized_table,
                    "summary": summarize_table(csv_path, raw_table),
                }
            )
        condition_records.append(
            {
                "sample_id": sample_id,
                "query": source["blind"]["query"],
                "conditions": {
                    "schema_only": {
                        "description": "table names, columns, types, row counts; no rows",
                        "tables": [item["schema"] for item in table_contexts],
                    },
                    "full_data": {
                        "description": "same schema plus complete CSV files",
                        "tables": [item["schema"] for item in table_contexts],
                    },
                    "summary_full_data": {
                        "description": "same complete CSV files plus deterministic summaries",
                        "tables": [
                            {
                                **item["schema"],
                                "deterministic_summary": item["summary"],
                            }
                            for item in table_contexts
                        ],
                    },
                },
            }
        )
    write_jsonl(output / "inputs/ablation_conditions_15.jsonl", condition_records)

    write_jsonl(output / "references/gold_40.jsonl", gold_records)
    write_json(output / "references/oracles_20.json", oracles)
    reference_rows = []
    for oracle in oracles:
        reference_rows.append(
            {
                "sample_id": oracle["id"],
                "status": oracle["status"],
                "source": oracle["source"],
                "row_count": oracle["rowCount"],
                "reference_chart": (
                    f"charts/{Path(oracle['chartPath']).name}"
                    if oracle.get("chartPath")
                    else ""
                ),
                "candidate_count": len(oracle.get("candidateVisuals", [])),
                "reference_risks_json": json.dumps(
                    oracle.get("referenceRisks", []), ensure_ascii=False
                ),
            }
        )
        if oracle.get("spec"):
            write_json(
                output / "references/specs" / f"{oracle['id']}.json",
                oracle["spec"],
            )
        for candidate in oracle.get("candidateVisuals", []):
            write_json(
                output / "references/specs" / f"{candidate['id']}.json",
                candidate["spec"],
            )
    write_csv(
        output / "references/reference_index_20.csv",
        [
            "sample_id",
            "status",
            "source",
            "row_count",
            "reference_chart",
            "candidate_count",
            "reference_risks_json",
        ],
        reference_rows,
    )
    (output / "references/charts").mkdir(parents=True, exist_ok=True)
    for chart in (workbench / "public/reference-charts").glob("*.svg"):
        shutil.copy2(chart, output / "references/charts" / chart.name)

    write_json(
        output / "baselines/deepseek_direct/baseline_20_dashboard_records.json",
        results,
    )
    write_json(
        output / "baselines/deepseek_direct/ablation_15_three_conditions.json",
        ablation,
    )
    baseline_run_names = [
        "deepseek_v4_flash_pilot20.jsonl",
        "deepseek_v4_flash_ablation_schema_only_15.jsonl",
        "deepseek_v4_flash_ablation_full_data_15.jsonl",
        "deepseek_v4_flash_ablation_summary_full_data_15.jsonl",
    ]
    (output / "baselines/deepseek_direct/raw_runs").mkdir(parents=True, exist_ok=True)
    for name in baseline_run_names:
        shutil.copy2(
            toolkit_root / "runs" / name,
            output / "baselines/deepseek_direct/raw_runs" / name,
        )
    for condition in ("schema_only", "full_data", "summary_full_data"):
        chart_dir = workbench / "public/charts/ablation" / condition
        (output / "baselines/deepseek_direct/charts" / condition).mkdir(
            parents=True, exist_ok=True
        )
        for chart in chart_dir.glob("*.svg"):
            shutil.copy2(
                chart,
                output / "baselines/deepseek_direct/charts" / condition / chart.name,
            )

    doc_copies = {
        toolkit_root / "docs/error_taxonomy.md": output / "docs/ERROR_TAXONOMY.md",
        toolkit_root / "docs/experiment_protocol.md": output / "docs/ORIGINAL_EXPERIMENT_PROTOCOL.md",
        toolkit_root / "docs/dataset_catalog.md": output / "docs/DATASET_CATALOG.md",
        toolkit_root / "docs/discovery_pilot_40.md": output / "docs/PILOT_40_INVENTORY.md",
        toolkit_root / "data/pilot/SOURCE.json": output / "metadata/SOURCE.json",
        toolkit_root / "schemas/vega-lite-v6.schema.json": output / "schemas/vega-lite-v6.schema.json",
    }
    for source, destination in doc_copies.items():
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)

    write_csv(
        output / "metadata/sample_index_40.csv",
        list(metadata_rows[0].keys()),
        metadata_rows,
    )
    exclusions_path = toolkit_root / "data/pilot/pilot_15_input_ablation_exclusions.csv"
    shutil.copy2(exclusions_path, output / "metadata/ablation_exclusions_5.csv")

    write_json(
        output / "schemas/system_output.schema.json",
        {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "title": "NL2VIS system output",
            "type": "object",
            "required": ["sample_id", "system", "run_id", "vega_lite_spec"],
            "properties": {
                "sample_id": {"type": "string"},
                "system": {"type": "string"},
                "system_version": {"type": ["string", "null"]},
                "run_id": {"type": "string"},
                "input_condition": {
                    "enum": [
                        "schema_only",
                        "full_data",
                        "summary_full_data",
                        "custom",
                    ]
                },
                "answerable": {"type": ["boolean", "null"]},
                "reason_unanswerable": {"type": ["string", "null"]},
                "analysis_plan": {"type": ["object", "null"]},
                "vega_lite_spec": {"type": ["object", "null"]},
                "natural_language_answer": {"type": ["string", "null"]},
                "latency_seconds": {"type": ["number", "null"]},
                "error": {"type": ["string", "null"]},
            },
            "additionalProperties": True,
        },
    )
    write_json(
        output / "schemas/human_evaluation.schema.json",
        {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "title": "NL2VIS human evaluation",
            "type": "object",
            "required": ["sample_id", "run_id", "quality", "severity", "review_status"],
            "properties": {
                "sample_id": {"type": "string"},
                "run_id": {"type": "string"},
                "quality": {"enum": ["pass", "fail", "partial", "excluded"]},
                "severity": {"enum": ["S0", "S1", "S2", "S3", "S4"]},
                "error_tags": {"type": "array", "items": {"type": "string"}},
                "candidate_match": {"type": ["string", "null"]},
                "reviewer": {"type": "string"},
                "review_status": {"enum": ["draft", "confirmed"]},
                "note": {"type": "string"},
            },
        },
    )
    write_jsonl(
        output / "templates/system_output_template.jsonl",
        [
            {
                "sample_id": "viseval-64",
                "system": "your-nl2vis-system",
                "system_version": "commit-or-version",
                "run_id": "viseval-64-run-1",
                "input_condition": "full_data",
                "answerable": True,
                "reason_unanswerable": None,
                "analysis_plan": None,
                "vega_lite_spec": None,
                "natural_language_answer": None,
                "latency_seconds": None,
                "error": None,
            }
        ],
    )
    write_csv(
        output / "templates/human_evaluation_template.csv",
        [
            "sample_id",
            "run_id",
            "quality",
            "severity",
            "error_tags_json",
            "candidate_match",
            "reviewer",
            "review_status",
            "note",
        ],
        [
            {
                "sample_id": record["sample_id"],
                "run_id": "",
                "quality": "",
                "severity": "",
                "error_tags_json": "[]",
                "candidate_match": "",
                "reviewer": "",
                "review_status": "draft",
                "note": "",
            }
            for record in blind_records
            if record["sample_id"] in evaluated_ids
        ],
    )

    tools = [
        "check_vegalite_outputs.py",
        "prepare_vegalite_render_bundle.py",
        "validate_vegalite_schema.py",
        "validate_system_eval_bundle.py",
        "compile_render_vegalite.js",
        "summarize_results.py",
    ]
    (output / "tools").mkdir(parents=True, exist_ok=True)
    for name in tools:
        shutil.copy2(toolkit_root / "scripts" / name, output / "tools" / name)

    write_text(
        output / "README.md",
        f"""
# NL2VIS System Evaluation Bundle

版本：v1 · {date.today():%Y-%m-%d}

这是供正在开发的 NL2VIS 系统进行离线评测和对照实验的研究包。它包含 40 条发现性任务、46 个完整 CSV 表、20 条已经运行过 DeepSeek 直接生成基线的样例，以及其中 15 条三输入条件对照样例。

## 最快使用方式

1. 用 `inputs/evaluated_20.jsonl` 先跑与现有 DeepSeek 基线一一对应的 20 条任务。
2. 系统只读取 `inputs/` 和 `tables/`；生成阶段不要读取 `references/`、`baselines/` 或 `metadata/`。
3. 按 `schemas/system_output.schema.json` 保存每次输出。
4. 用 `references/oracles_20.json`、参考图、SQL/VQL 与结果表进行人工语义复核。
5. 如需比较输入信息量，使用 `inputs/ablation_conditions_15.jsonl`，分别跑 `schema_only`、`full_data`、`summary_full_data`。

## 数据分层

- `discovery_40`：完整发现性样本，不适合宣称总体准确率。
- `evaluated_20`：已存在 DeepSeek 直接生成基线的可比子集。
- `ablation_15`：三种输入条件均已真实调用 DeepSeek 的严格控制变量子集。

## 防止答案泄漏

`inputs/` 是盲测输入；`references/` 是评测端金标准；`baselines/` 是既有模型输出。三者必须在系统生成阶段隔离。DeepSeek 输出与 Codex 预标注从未被写入正确答案。

详细接入、评分与限制分别见 `docs/INTEGRATION_GUIDE.md`、`docs/SCORING_PROTOCOL.md` 和 `docs/KNOWN_ISSUES.md`。
""",
    )
    write_text(
        output / "docs/INTEGRATION_GUIDE.md",
        """
# 接入指南

## 1. 输入

每条 JSONL 记录包含 `sample_id`、自然语言 `query`、语言、数据集分层和 `tables`。每张表提供表名、完整 CSV 相对路径、行数、字段名与字段类型。

推荐先跑 `evaluated_20.jsonl`。读取 `tables[].file` 指向的完整 CSV，将查询和数据交给系统，并要求输出 Vega-Lite v6。

## 2. 三条件对照

`ablation_conditions_15.jsonl` 给出同一任务的三种上下文：

- `schema_only`：表名、字段、类型、行数，不提供数据行。
- `full_data`：相同表结构加完整 CSV。
- `summary_full_data`：完整 CSV 加确定性统计总结。

三组必须固定系统版本、提示词、温度、工具权限和输出约束。每个样例每种条件至少运行一次；如研究可靠性，建议独立重复 3 次。

## 3. 输出

每次运行写一条 JSONL，至少保存样例 ID、系统版本、唯一 run ID、输入条件、answerable 判断、Vega-Lite spec、文字答案、耗时和错误。不要只保存最终图片，否则无法检查数据处理与编码错误。

## 4. Vega-Lite 数据绑定

建议生成规范使用 `{"data":{"name":"source"}}`。渲染时由评测器绑定对应表。多表任务如果系统先执行连接，可将连接后的记录绑定为 `source`，同时另存连接计划和中间结果。

## 5. 盲评

生成结束前不要让系统访问 `references/`。评测时再打开参考答案。多个合法候选的样例匹配任一候选即可；仅有分析答案或语义约束的样例不能按像素相似度判分。
""",
    )
    write_text(
        output / "docs/SCORING_PROTOCOL.md",
        """
# 评分协议

## 双层评分

第一层是自动可执行性，不代表语义正确：

1. JSON 可解析；
2. 通过 Vega-Lite v6 Schema；
3. 可编译；
4. 可渲染；
5. 渲染非空。

第二层是人工语义评分：

- `pass / S0`：任务、数据、处理、编码和可读性均满足要求；
- `partial / S1-S2`：主体正确但存在轻微或局部缺陷；
- `fail / S3`：关键语义错误、错误拒绝或图表无法使用；
- `fail / S4`：安全、隐私或严重不可控问题；
- `excluded`：样例或参考答案本身不足以可靠判断。

## 必查语义

字段和表是否正确；连接键是否正确；过滤、分组、聚合、去重、派生指标、时间解析、Top-K 执行顺序是否正确；图表类型、轴、颜色、堆叠、比例尺和排序是否正确；图表是否可读；文字答案是否与代码和图表一致。

## 参考答案等级

- `verified-series`：数据集提供期望序列，可生成参考图和结果表；
- `executed`：参考 SQL 已在本地只读执行；
- `multiple-valid`：存在多个合法候选，匹配任一候选即可；
- `answer-only`：只有期望分析结论，没有唯一 Vega-Lite 真值；
- `constraints-only`：只有任务约束和风险；
- `execution-failed`：参考查询无法执行，不能作为确定真值。

## 建议报告

分别报告自动可执行率、人工语义通过率、静默错误率、拒绝率、各一级/二级错误计数、三条件差异和重复运行一致性。分母必须注明排除样例数量，不要把 40 条发现性小样本解释为总体准确率。
""",
    )
    write_text(
        output / "docs/KNOWN_ISSUES.md",
        """
# 已知问题与使用边界

1. `viseval-293`：自然语言要求 max wind speed，但来源参考 SQL 使用 max gust speed，真值存在冲突。
2. `text2vis-70`：`expected_answer` 为 `None`，而摘要又声称 1998 和 2000 是离群年，来源标注内部矛盾。
3. `text2vis-199`：源 CSV 存在未正确引用的逗号，可能造成列错位；建议标记为数据表示鲁棒性案例。
4. 部分 nvBench 2.0 候选图是多合法解释，不存在唯一参考图。
5. Self-CN 是项目自建任务，只提供约束；部分数据反例强度不足，例如错误公式可能在当前小表上偶然得到相同数值。
6. Robustness-Pairs 依据 nvBench-Rob 思路构建，但不是官方 nvBench-Rob 数据。
7. 5 条样例未进入三条件实验：3 条完整表过大导致上下文风险，1 条 nvBench 2.0 年份转换污染，另含对应鲁棒性改写。
8. 自动渲染成功只说明规范可执行，不说明语义正确；“静默错误”必须通过参考查询、结果表和人工复核识别。
9. 当前网页中的人工审核保存在浏览器本地，未可靠导出到本包；本包只提供空白人工评测模板。`baseline_20_dashboard_records.json` 中的结论属于 Codex 预标注或自动证据，不得冒充最终人工金标准。
""",
    )
    write_text(
        output / "docs/PROVENANCE_AND_LICENSE.md",
        """
# 来源与许可说明

详细版本记录见 `metadata/SOURCE.json`。

- VisEval：Microsoft VisEval GitHub 仓库，记录版本 `e31f904bce65`；仓库 MIT，数据用于研究。
- nvBench / Robustness-Pairs：参考 nvBench 与 nvBench-Rob 方法思路；本包中的改写配对为项目生成，不是官方 nvBench-Rob 数据。
- nvBench 2.0：记录版本 `f664a45c4d82`；当前来源清单仍标记为 `NEEDS_VERIFICATION_BEFORE_REDISTRIBUTION`。本包仅建议项目内部评测，公开发布前必须重新核验许可。
- Text2Vis：Hugging Face `mizanurr/Text2Vis`，记录版本 `f065a8148c70`，MIT。
- Self-CN：项目自建，版本 `self-cn-v1`。

本导出包没有修改上游任务语义，也没有声称重新授权上游数据。公开发布、论文附件或跨机构分发前，应逐项核对上游许可和引用要求。
""",
    )
    write_text(
        output / "docs/OUTPUT_CONTRACT.md",
        """
# 输出契约

系统输出使用 UTF-8 JSONL，每行对应一次独立运行。建议字段：

- `sample_id`：必须与输入一致；
- `system`、`system_version`、`run_id`：保证可追溯；
- `input_condition`：三条件之一或 `custom`；
- `answerable`、`reason_unanswerable`；
- `analysis_plan`：表、字段、连接、过滤、聚合、派生指标、排序、图表和假设；
- `vega_lite_spec`：Vega-Lite v6 对象，不能是 Markdown 代码块字符串；
- `natural_language_answer`：分析类任务的显式结论；
- `latency_seconds`、`error`。

正式实验还应在运行级元数据中保存随机参数、系统提示、工具权限、数据输入方式和代码提交版本。
""",
    )

    manifest = {
        "name": BUNDLE_NAME,
        "version": "1.0.0",
        "created": f"{date.today():%Y-%m-%d}",
        "purpose": "internal NL2VIS evaluation and controlled input ablation",
        "counts": {
            "discovery_cases": len(blind_records),
            "evaluated_cases": len(evaluated_ids),
            "ablation_cases": len(ablation_ids),
            "ablation_calls_included": ablation["experiment"]["calls"],
            "csv_tables": len(table_names),
            "reference_oracles": len(oracles),
            "reference_charts": len(list((output / "references/charts").glob("*.svg"))),
        },
        "separation": {
            "blind_inputs": "inputs/",
            "evaluator_only_references": "references/",
            "prior_model_outputs": "baselines/",
        },
        "human_review_exported": False,
        "human_review_note": "browser-local confirmed reviews were not available as a reliable export",
        "redistribution_warning": "nvBench 2.0 license must be verified before public redistribution",
    }
    write_json(output / "MANIFEST.json", manifest)

    file_paths = sorted(
        path for path in output.rglob("*") if path.is_file() and path.name != "SHA256SUMS.txt"
    )
    checksum_lines = [
        f"{sha256(path)}  {path.relative_to(output).as_posix()}" for path in file_paths
    ]
    write_text(output / "SHA256SUMS.txt", "\n".join(checksum_lines))

    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
        for path in sorted(output.rglob("*")):
            if path.is_file():
                bundle.write(path, f"{BUNDLE_NAME}/{path.relative_to(output).as_posix()}")

    print(
        json.dumps(
            {
                "bundle": str(output),
                "archive": str(archive),
                "cases": len(blind_records),
                "evaluated": len(evaluated_ids),
                "ablation": len(ablation_ids),
                "tables": len(table_names),
                "files": len(list(output.rglob("*"))),
                "zip_bytes": archive.stat().st_size,
                "zip_sha256": sha256(archive),
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
