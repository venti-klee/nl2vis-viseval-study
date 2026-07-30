#!/usr/bin/env python3
from __future__ import annotations

import csv
import copy
import json
import re
import sqlite3
from pathlib import Path
from typing import Any


SITE = Path(__file__).resolve().parents[1]
SOURCE = SITE.parent / "nl2vis_direct_llm_defect_study_toolkit" / "nl2vis_defect_study"
MANIFEST = SOURCE / "data/pilot/pilot_20_deepseek.csv"

REFERENCE_RISKS = {
    "viseval-293": [
        "自然语言使用 max wind speed，参考 SQL 使用 max_gust_speed_mph；参考答案存在字段真值歧义。",
    ],
    "robust-316-original": [
        "original 与 variant 的任务语义并不严格等价，不宜直接计算配对鲁棒性分数。",
    ],
    "robust-316-variant": [
        "original 与 variant 的任务语义并不严格等价，不宜直接计算配对鲁棒性分数。",
    ],
    "nvbench2-test-608": [
        "年份字段在数据转换阶段已被污染为微秒时间戳；执行结果不能直接归因于模型。",
    ],
    "self-cn-02": [
        "当前每张订单只有一行，错误的 mean(revenue) 可能与正确客单价得到相同数值，反例强度不足。",
    ],
}


def parse_value(value: str, kind: str) -> Any:
    if value == "":
        return None
    if kind == "quantitative":
        try:
            number = float(value)
            return int(number) if number.is_integer() else number
        except ValueError:
            return value
    return value


def quote_identifier(value: str) -> str:
    return '"' + value.replace('"', '""') + '"'


def load_tables(connection: sqlite3.Connection, tables: list[dict]) -> None:
    for table in tables:
        columns = table.get("columns", [])
        definitions = []
        for column in columns:
            sqlite_type = "REAL" if column.get("type") == "quantitative" else "TEXT"
            definitions.append(f"{quote_identifier(column['name'])} {sqlite_type}")
        table_name = quote_identifier(table["name"])
        connection.execute(f"CREATE TABLE {table_name} ({', '.join(definitions)})")
        path = SOURCE / table["path"]
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            rows = list(csv.DictReader(handle))
        placeholders = ", ".join("?" for _ in columns)
        values = [
            [
                parse_value(row.get(column["name"], ""), column.get("type", "unknown"))
                for column in columns
            ]
            for row in rows
        ]
        connection.executemany(
            f"INSERT INTO {table_name} VALUES ({placeholders})",
            values,
        )


def execute_reference_sql(sql: str, tables: list[dict]) -> tuple[list[str], list[dict], str | None]:
    connection = sqlite3.connect(":memory:")
    try:
        load_tables(connection, tables)
        cursor = connection.execute(sql)
        columns = [item[0] for item in cursor.description or []]
        raw_rows = cursor.fetchmany(501)
        warning = None
        if len(raw_rows) > 500:
            raw_rows = raw_rows[:500]
            warning = "参考 SQL 返回超过500行，网页仅保留前500行。"
        rows = [dict(zip(columns, row)) for row in raw_rows]
        return columns, rows, warning
    finally:
        connection.close()


def mark_for(chart_type: str) -> str:
    value = chart_type.lower()
    if "scatter" in value:
        return "point"
    if "bubble" in value:
        return "circle"
    if "line" in value:
        return "line"
    if "box" in value:
        return "boxplot"
    return "bar"


def scalar_type(values: list[Any], mark: str, channel: str) -> str:
    if channel == "y":
        return "quantitative"
    if mark in {"point", "circle"} and values and all(isinstance(value, (int, float)) for value in values if value is not None):
        return "quantitative"
    return "nominal"


def build_spec(rows: list[dict], gold: dict, title: str) -> dict | None:
    if not rows:
        return None
    chart_type = str(gold.get("chart_type") or "bar")
    mark = mark_for(chart_type)
    x_values = [row.get("x") for row in rows]
    y_values = [row.get("y") for row in rows]
    encoding: dict[str, Any] = {
        "x": {
            "field": "x",
            "type": scalar_type(x_values, mark, "x"),
            "title": str(gold.get("x") or "X"),
        },
        "y": {
            "field": "y",
            "type": scalar_type(y_values, mark, "y"),
            "title": str(gold.get("y") or "Y"),
        },
        "tooltip": [
            {"field": "x", "type": scalar_type(x_values, mark, "x"), "title": str(gold.get("x") or "X")},
            {"field": "y", "type": "quantitative", "title": str(gold.get("y") or "Y")},
        ],
    }
    if any("group" in row for row in rows):
        encoding["color"] = {
            "field": "group",
            "type": "nominal",
            "title": "Group",
        }
        encoding["tooltip"].append({"field": "group", "type": "nominal", "title": "Group"})
    if "stack" in chart_type.lower():
        encoding["y"]["stack"] = "zero"
    sort = gold.get("sort")
    if isinstance(sort, dict) and sort.get("order"):
        encoding["x"]["sort"] = sort.get("order")
    return {
        "$schema": "https://vega.github.io/schema/vega-lite/v6.json",
        "title": {"text": title, "subtitle": "Dataset executable reference"},
        "width": 520,
        "height": 280,
        "data": {"values": rows},
        "mark": {"type": mark, "tooltip": True},
        "encoding": encoding,
    }


def rows_from_expected(gold: dict) -> list[dict]:
    x_series = gold.get("expected_x_data") or []
    y_series = gold.get("expected_y_data") or []
    groups = gold.get("color_or_group") or []
    if not x_series or not y_series:
        return []
    rows: list[dict] = []
    for series_index, y_values in enumerate(y_series):
        x_values = x_series[min(series_index, len(x_series) - 1)]
        for index, y_value in enumerate(y_values):
            if index >= len(x_values):
                continue
            row = {"x": x_values[index], "y": y_value}
            if len(y_series) > 1:
                row["group"] = groups[series_index] if series_index < len(groups) else f"Series {series_index + 1}"
            rows.append(row)
    return rows


def canonicalize_sql_rows(columns: list[str], rows: list[dict]) -> list[dict]:
    canonical = []
    for source in rows:
        values = [source.get(column) for column in columns]
        if len(values) < 2:
            continue
        row = {"x": values[0], "y": values[1]}
        if len(values) >= 3:
            row["group"] = values[2]
        canonical.append(row)
    return canonical


def final_candidates(gold: dict) -> list[dict]:
    steps = gold.get("reasoning_steps") or {}
    answer = (steps.get("step_6") or {}).get("answer")
    return answer if isinstance(answer, list) else []


def read_table_rows(table: dict, limit: int = 500) -> list[dict]:
    path = SOURCE / table["path"]
    columns = table.get("columns", [])
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))[:limit]
    return [
        {
            column["name"]: parse_value(
                row.get(column["name"], ""), column.get("type", "unknown")
            )
            for column in columns
        }
        for row in rows
    ]


def build_candidate_visuals(
    sample_id: str, candidates: list[dict], tables: list[dict]
) -> list[dict]:
    if not candidates or not tables:
        return []
    values = read_table_rows(tables[0])
    type_lookup = {
        column["name"]: column.get("type", "unknown")
        for column in tables[0].get("columns", [])
    }
    vega_type = {
        "quantitative": "quantitative",
        "temporal": "temporal",
        "nominal": "nominal",
        "ordinal": "ordinal",
    }
    visuals = []
    for index, candidate in enumerate(candidates, start=1):
        spec = copy.deepcopy(candidate)
        spec["$schema"] = "https://vega.github.io/schema/vega-lite/v6.json"
        spec["title"] = {
            "text": f"Candidate {index}",
            "subtitle": "One valid interpretation recorded by the dataset",
        }
        spec["width"] = 320
        spec["height"] = 220
        spec["data"] = {"values": values}
        for channel, definition in (spec.get("encoding") or {}).items():
            if not isinstance(definition, dict):
                continue
            field = definition.get("field")
            if field:
                definition["type"] = vega_type.get(type_lookup.get(field, ""), "nominal")
            elif definition.get("aggregate") == "count":
                definition["type"] = "quantitative"
            if definition.get("aggregate") in {"mean", "median"}:
                definition["stack"] = None
        candidate_id = f"{sample_id}--candidate-{index}"
        display_spec = copy.deepcopy(spec)
        display_spec["data"] = {"name": "source"}
        visuals.append(
            {
                "id": candidate_id,
                "label": f"候选 {chr(64 + index)}",
                "mark": spec.get("mark"),
                "encoding": candidate.get("encoding", {}),
                "transform": candidate.get("transform", []),
                "spec": display_spec,
                "renderSpec": spec,
                "chartPath": f"/reference-charts/{candidate_id}.svg",
            }
        )
    return visuals


def main() -> None:
    with MANIFEST.open("r", encoding="utf-8-sig", newline="") as handle:
        manifest = list(csv.DictReader(handle))

    oracles = []
    render_bundle = []
    for item in manifest:
        sample_id = item["sample_id"]
        gold = json.loads(item.get("gold_semantics_json") or "{}")
        tables = json.loads(item.get("tables_json") or "[]")
        risks = list(REFERENCE_RISKS.get(sample_id, []))
        source = "constraints"
        status = "constraints-only"
        result_columns: list[str] = []
        result_rows: list[dict] = []
        chart_rows: list[dict] = []
        execution_error = None

        if gold.get("expected_x_data") and gold.get("expected_y_data"):
            source = "expected-series"
            status = "verified-series"
            chart_rows = rows_from_expected(gold)
            result_columns = list(chart_rows[0].keys()) if chart_rows else []
            result_rows = chart_rows
        elif gold.get("source_sql"):
            source = "reference-sql"
            try:
                result_columns, result_rows, warning = execute_reference_sql(
                    str(gold["source_sql"]), tables
                )
                if warning:
                    risks.append(warning)
                chart_rows = canonicalize_sql_rows(result_columns, result_rows)
                status = "executed"
            except Exception as error:  # reference failures must remain visible
                status = "execution-failed"
                execution_error = f"{type(error).__name__}: {error}"
        elif final_candidates(gold):
            source = "candidate-set"
            status = "multiple-valid"
        elif gold.get("expected_answer") is not None:
            source = "expected-answer"
            status = "answer-only"

        spec = build_spec(chart_rows, gold, f"{sample_id} reference")
        candidates = final_candidates(gold)
        candidate_visuals = build_candidate_visuals(sample_id, candidates, tables)
        public_candidate_visuals = [
            {key: value for key, value in visual.items() if key != "renderSpec"}
            for visual in candidate_visuals
        ]
        chart_path = f"/reference-charts/{sample_id}.svg" if spec else None
        oracle = {
            "id": sample_id,
            "status": status,
            "source": source,
            "referenceRisks": risks,
            "executionError": execution_error,
            "resultColumns": result_columns,
            "resultRows": result_rows,
            "rowCount": len(result_rows),
            "spec": spec,
            "chartPath": chart_path,
            "candidates": candidates,
            "candidateVisuals": public_candidate_visuals,
        }
        oracles.append(oracle)
        if spec:
            render_bundle.append({"sample_id": sample_id, "spec": spec})
        render_bundle.extend(
            {"sample_id": visual["id"], "spec": visual["renderSpec"]}
            for visual in candidate_visuals
        )

    data_dir = SITE / "app/data"
    data_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / "reference-oracles.json").write_text(
        json.dumps(oracles, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (data_dir / "reference-render-bundle.json").write_text(
        json.dumps(render_bundle, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(
        f"generated {len(oracles)} reference records; "
        f"{len(render_bundle)} have canonical charts"
    )


if __name__ == "__main__":
    main()
