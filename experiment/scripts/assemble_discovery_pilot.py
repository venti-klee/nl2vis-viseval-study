#!/usr/bin/env python3
"""Assemble the 40-case discovery pilot from authoritative source files.

The script copies only the selected tables needed for the private research
pilot. It does not download sources and never labels method-inspired
robustness pairs as official nvBench-Rob data.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import re
import shutil
import sqlite3
import zipfile
from pathlib import Path
from typing import Any, Iterable


VISEVAL_SINGLE_IDS = ["64", "189", "293", "387", "4008", "4030"]
VISEVAL_MULTI_IDS = ["146", "526", "628", "4019"]
NVBENCH_ROBUST_IDS = ["316", "1007", "1214", "1556"]
NVBENCH2_INDICES = [0, 214, 608, 647, 720, 217, 379, 590]
TEXT2VIS_COMPLEX_IDS = ["0", "2", "30", "70", "161", "199"]
TEXT2VIS_UNANSWERABLE_IDS = ["60", "127"]

FIELDNAMES = [
    "sample_id",
    "dataset",
    "split",
    "stratum",
    "query",
    "language",
    "tables_json",
    "gold_semantics_json",
    "valid_interpretations_json",
    "answerable",
    "perturbation_group_id",
    "ambiguity_group_id",
    "source_version",
]


def json_text(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def infer_type(values: Iterable[str]) -> str:
    clean = [str(v).strip() for v in values if str(v).strip() not in {"", "null", "None"}]
    if not clean:
        return "unknown"
    numeric = 0
    temporal = 0
    for value in clean:
        try:
            float(value.replace(",", ""))
            numeric += 1
        except ValueError:
            pass
        if re.fullmatch(r"\d{4}([-/]\d{1,2}([-/]\d{1,2})?)?([ T].*)?", value):
            temporal += 1
    if numeric == len(clean):
        return "quantitative"
    if temporal >= max(1, len(clean) * 3 // 4):
        return "temporal"
    return "nominal"


def read_csv_rows(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with path.open("r", encoding="utf-8-sig", errors="replace", newline="") as handle:
        reader = csv.DictReader(handle)
        rows = list(reader)
        return list(reader.fieldnames or []), rows


def table_context(name: str, relative_path: str, actual_path: Path) -> dict[str, Any]:
    fields, rows = read_csv_rows(actual_path)
    columns = [
        {
            "name": field,
            "type": infer_type(row.get(field, "") for row in rows[:100]),
        }
        for field in fields
    ]
    return {
        "name": name,
        "path": relative_path,
        "columns": columns,
        "sample_rows": rows[:10],
        "row_count": len(rows),
    }


def sql_tables(sql: str) -> list[str]:
    found = re.findall(r"\b(?:FROM|JOIN)\s+([A-Za-z_][A-Za-z0-9_]*)", sql, re.I)
    return list(dict.fromkeys(found))


def find_case_insensitive(directory: Path, stem: str) -> Path:
    matches = [p for p in directory.glob("*.csv") if p.stem.casefold() == stem.casefold()]
    if len(matches) != 1:
        raise FileNotFoundError(f"无法唯一定位表 {stem}，目录 {directory}，匹配 {matches}")
    return matches[0]


def copy_table(
    source: Path,
    tables_dir: Path,
    sample_id: str,
    logical_name: str,
    renames: dict[str, str] | None = None,
) -> dict[str, Any]:
    destination = tables_dir / f"{sample_id}__{source.name}"
    if not renames:
        shutil.copyfile(source, destination)
    else:
        fields, rows = read_csv_rows(source)
        new_fields = [renames.get(field, field) for field in fields]
        with destination.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=new_fields)
            writer.writeheader()
            for row in rows:
                writer.writerow({renames.get(key, key): value for key, value in row.items()})
    relative = f"data/pilot/tables/{destination.name}"
    return table_context(logical_name, relative, destination)


def extract_zip_member(
    archive: Path,
    predicate,
    destination: Path,
) -> Path:
    with zipfile.ZipFile(archive) as zf:
        matches = [name for name in zf.namelist() if predicate(name)]
        if len(matches) != 1:
            raise FileNotFoundError(f"ZIP成员匹配数为 {len(matches)}：{matches[:10]}")
        with zf.open(matches[0]) as source, destination.open("wb") as target:
            shutil.copyfileobj(source, target)
    return destination


def base_row(
    *,
    sample_id: str,
    dataset: str,
    stratum: str,
    query: str,
    tables: list[dict[str, Any]],
    gold: dict[str, Any],
    valid: list[dict[str, Any]] | None = None,
    answerable: bool = True,
    perturbation_group_id: str = "",
    ambiguity_group_id: str = "",
    source_version: str,
    split: str = "test",
    language: str = "en",
) -> dict[str, str]:
    return {
        "sample_id": sample_id,
        "dataset": dataset,
        "split": split,
        "stratum": stratum,
        "query": query,
        "language": language,
        "tables_json": json_text(tables),
        "gold_semantics_json": json_text(gold),
        "valid_interpretations_json": json_text(valid or []),
        "answerable": "true" if answerable else "false",
        "perturbation_group_id": perturbation_group_id,
        "ambiguity_group_id": ambiguity_group_id,
        "source_version": source_version,
    }


def viseval_gold(item: dict[str, Any]) -> dict[str, Any]:
    vis = item["vis_obj"]
    return {
        "source_sql": item["vis_query"]["data_part"]["sql_part"],
        "source_vql": item["vis_query"]["VQL"],
        "chart_type": vis["chart"],
        "x": vis["x_name"],
        "y": vis["y_name"],
        "color_or_group": vis.get("classify", []),
        "sort": vis.get("sort"),
        "expected_x_data": vis.get("x_data"),
        "expected_y_data": vis.get("y_data"),
        "hardness": item["hardness"],
    }


def build_viseval(
    root: Path, tables_dir: Path, source_version: str
) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    selections = [
        ("visEval_single.json", VISEVAL_SINGLE_IDS, "single_table"),
        ("visEval_multiple.json", VISEVAL_MULTI_IDS, "multi_table"),
    ]
    for filename, ids, stratum in selections:
        dataset = json.loads((root / filename).read_text(encoding="utf-8"))
        for key in ids:
            item = dataset[key]
            sample_id = f"viseval-{key}"
            sql = item["vis_query"]["data_part"]["sql_part"]
            contexts = []
            for table in sql_tables(sql):
                source = find_case_insensitive(root / "databases" / item["db_id"], table)
                contexts.append(copy_table(source, tables_dir, sample_id, table))
            rows.append(
                base_row(
                    sample_id=sample_id,
                    dataset="VisEval",
                    stratum=stratum,
                    query=item["nl_queries"][0],
                    tables=contexts,
                    gold=viseval_gold(item),
                    source_version=source_version,
                )
            )
    return rows


def extract_nvbench_table(
    archive: Path,
    db_id: str,
    table: str,
    temp_dir: Path,
) -> Path:
    destination = temp_dir / f"{db_id}__{table}.csv"
    with zipfile.ZipFile(archive) as zf:
        csv_matches = [
            name
            for name in zf.namelist()
            if name.casefold().endswith(f"database/{db_id}/{table}.csv".casefold())
            and not name.startswith("__MACOSX/")
        ]
        if len(csv_matches) == 1:
            with zf.open(csv_matches[0]) as source, destination.open("wb") as target:
                shutil.copyfileobj(source, target)
            return destination

        sqlite_suffix = f"database/{db_id}/{db_id}.sqlite".casefold()
        sqlite_matches = [
            name
            for name in zf.namelist()
            if name.casefold().endswith(sqlite_suffix)
            and not name.startswith("__MACOSX/")
        ]
        if len(sqlite_matches) != 1:
            raise FileNotFoundError(
                f"无法为 {db_id}.{table} 唯一定位CSV或SQLite："
                f"csv={csv_matches}, sqlite={sqlite_matches}"
            )
        sqlite_path = temp_dir / f"{db_id}.sqlite"
        with zf.open(sqlite_matches[0]) as source, sqlite_path.open("wb") as target:
            shutil.copyfileobj(source, target)

    connection = sqlite3.connect(sqlite_path)
    try:
        names = [
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        ]
        matched = [name for name in names if name.casefold() == table.casefold()]
        if len(matched) != 1:
            raise FileNotFoundError(
                f"SQLite中无法唯一定位表 {table}，可用表：{names}"
            )
        cursor = connection.execute(f'SELECT * FROM "{matched[0]}"')
        fields = [item[0] for item in cursor.description]
        with destination.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(fields)
            writer.writerows(cursor.fetchall())
    finally:
        connection.close()
    return destination


ROBUST_VARIANTS = {
    "316": {
        "kind": "query_paraphrase",
        "query": "For every date, count the records whose maximum temperature is above 85 degrees.",
        "renames": {},
    },
    "1007": {
        "kind": "query_paraphrase",
        "query": "Using a pie chart, count products by product type when their price is above 1000 or below 500.",
        "renames": {},
    },
    "1214": {
        "kind": "schema_synonym",
        "query": "Show the relationship between the number of dorms and total capacity and group by gender with a group scatter chart.",
        "renames": {"student_capacity": "student_limit"},
    },
    "1556": {
        "kind": "schema_synonym",
        "query": "For employees whose given name contains D or S, show how annual pay changes over employment start date in a line chart.",
        "renames": {
            "FIRST_NAME": "given_name",
            "first_name": "given_name",
            "HIRE_DATE": "employment_start_date",
            "hire_date": "employment_start_date",
            "SALARY": "annual_pay",
            "salary": "annual_pay",
        },
    },
}


def replace_identifiers(value: Any, renames: dict[str, str]) -> Any:
    if isinstance(value, str):
        result = value
        for old, new in renames.items():
            result = re.sub(rf"\b{re.escape(old)}\b", new, result, flags=re.I)
        return result
    if isinstance(value, list):
        return [replace_identifiers(x, renames) for x in value]
    if isinstance(value, dict):
        return {key: replace_identifiers(val, renames) for key, val in value.items()}
    return value


def build_robustness_pairs(
    nvbench_json: Path,
    database_archive: Path,
    tables_dir: Path,
    temp_dir: Path,
    source_version: str,
) -> list[dict[str, str]]:
    dataset = json.loads(nvbench_json.read_text(encoding="utf-8"))
    rows: list[dict[str, str]] = []
    for key in NVBENCH_ROBUST_IDS:
        item = dataset[key]
        sql = item["vis_query"]["data_part"]["sql_part"]
        refs = sql_tables(sql)
        if len(refs) != 1:
            raise ValueError(f"鲁棒性样本要求单表，{key} 实际为 {refs}")
        source = extract_nvbench_table(database_archive, item["db_id"], refs[0], temp_dir)
        group_id = f"robust-{key}"
        original_id = f"robust-{key}-original"
        original_table = copy_table(source, tables_dir, original_id, refs[0])
        gold = {
            "nvbench_key": key,
            "source_sql": sql,
            "source_vql": item["vis_query"]["VQL"],
            "chart_type": item["vis_obj"]["chart"],
            "x": item["vis_obj"]["x_name"],
            "y": item["vis_obj"]["y_name"],
            "color_or_group": item["vis_obj"].get("classify", []),
            "perturbation": "original",
        }
        rows.append(
            base_row(
                sample_id=original_id,
                dataset="Robustness-Pairs",
                stratum="paired_robustness",
                query=item["nl_queries"][0],
                tables=[original_table],
                gold=gold,
                perturbation_group_id=group_id,
                source_version=source_version,
            )
        )

        variant = ROBUST_VARIANTS[key]
        variant_id = f"robust-{key}-variant"
        variant_table = copy_table(
            source,
            tables_dir,
            variant_id,
            refs[0],
            renames=variant["renames"],
        )
        variant_gold = replace_identifiers(gold, variant["renames"])
        variant_gold["perturbation"] = variant["kind"]
        variant_gold["field_renames"] = variant["renames"]
        rows.append(
            base_row(
                sample_id=variant_id,
                dataset="Robustness-Pairs",
                stratum="paired_robustness",
                query=variant["query"],
                tables=[variant_table],
                gold=variant_gold,
                perturbation_group_id=group_id,
                source_version=source_version,
            )
        )
    return rows


def build_nvbench2(
    test_json: Path,
    database_archive: Path,
    tables_dir: Path,
    temp_dir: Path,
    source_version: str,
) -> list[dict[str, str]]:
    dataset = json.loads(test_json.read_text(encoding="utf-8"))
    rows: list[dict[str, str]] = []
    for index in NVBENCH2_INDICES:
        item = dataset[index]
        sample_id = f"nvbench2-test-{index}"
        extracted = extract_zip_member(
            database_archive,
            lambda name: (
                name.casefold().endswith(f"database_csv/{item['csv_file']}".casefold())
                and not name.startswith("__MACOSX/")
            ),
            temp_dir / f"nvbench2-{index}.csv",
        )
        logical_name = Path(item["csv_file"].split("@", 1)[1]).stem
        context = copy_table(extracted, tables_dir, sample_id, logical_name)
        interpretations = json.loads(item["gold_answer"])
        steps = json.loads(item["steps"])
        rows.append(
            base_row(
                sample_id=sample_id,
                dataset="nvBench-2.0",
                stratum="ambiguity",
                query=item["nl_query"],
                tables=[context],
                gold={
                    "source_index": index,
                    "source_csv_file": item["csv_file"],
                    "reasoning_steps": steps,
                    "valid_interpretation_count": len(interpretations),
                },
                valid=interpretations,
                ambiguity_group_id=sample_id,
                source_version=source_version,
            )
        )
    return rows


def write_text2vis_table(table_data: str, destination: Path) -> None:
    reader = csv.reader(io.StringIO(table_data))
    rows = list(reader)
    if not rows:
        raise ValueError("Text2Vis Table Data为空")
    width = max(len(row) for row in rows)
    rows = [row + [""] * (width - len(row)) for row in rows]
    with destination.open("w", encoding="utf-8", newline="") as handle:
        csv.writer(handle).writerows(rows)


def build_text2vis(
    source_csv: Path, tables_dir: Path, source_version: str
) -> list[dict[str, str]]:
    with source_csv.open("r", encoding="utf-8-sig", newline="") as handle:
        dataset = {row["ID"]: row for row in csv.DictReader(handle)}
    rows: list[dict[str, str]] = []
    for source_id in TEXT2VIS_COMPLEX_IDS + TEXT2VIS_UNANSWERABLE_IDS:
        item = dataset[source_id]
        is_unanswerable = item["unanswerable"] == "1"
        sample_id = f"text2vis-{source_id}"
        table_path = tables_dir / f"{sample_id}__{item['Dataset Name']}"
        write_text2vis_table(item["Table Data"], table_path)
        context = table_context(
            Path(item["Dataset Name"]).stem,
            f"data/pilot/tables/{table_path.name}",
            table_path,
        )
        rows.append(
            base_row(
                sample_id=sample_id,
                dataset="Text2Vis",
                stratum="unanswerable" if is_unanswerable else "complex",
                query=item["Question"],
                tables=[context],
                gold={
                    "source_id": source_id,
                    "expected_answer": item["Answer"],
                    "chart_type": item["Chart Type"],
                    "x_axis_label": item["X-Axis Label"],
                    "y_axis_label": item["Y-Axis Label"],
                    "summary": item["Summary"],
                    "complexity": item["complexity"],
                    "high_level_category": item["High-Level Category"],
                    "low_level_category": item["Low-Level Category"],
                },
                answerable=not is_unanswerable,
                source_version=source_version,
            )
        )
    return rows


SELF_TABLES = {
    "cn_sales.csv": [
        ["date", "region", "category", "order_id", "customer_id", "revenue", "cost", "units", "returned"],
        ["2024-01-15", "华东", "办公用品", "O001", "C01", "1200", "780", "12", "0"],
        ["2024-01-15", "华东", "电子产品", "O001", "C01", "3200", "2600", "2", "0"],
        ["2024-03-02", "华南", "办公用品", "O002", "C02", "900", "500", "9", "0"],
        ["2024-06-18", "华北", "家具", "O003", "C03", "4500", "3000", "3", "1"],
        ["2024-09-08", "华南", "电子产品", "O004", "C04", "2800", "2100", "2", "0"],
        ["2025-01-11", "华东", "家具", "O005", "C02", "5100", "3600", "3", "0"],
        ["2025-02-20", "华南", "办公用品", "O006", "C05", "1500", "820", "15", "0"],
        ["2025-04-07", "华北", "电子产品", "O007", "C06", "6200", "5400", "4", "0"],
        ["2025-07-19", "华东", "办公用品", "O008", "C07", "1800", "920", "18", "1"],
        ["2025-10-03", "华南", "家具", "O009", "C08", "4700", "3200", "2", "0"],
    ],
    "cn_campaigns.csv": [
        ["month", "channel", "spend", "impressions", "clicks", "conversions", "revenue"],
        ["2025-01", "搜索广告", "20000", "300000", "12000", "520", "68000"],
        ["2025-01", "短视频", "18000", "900000", "18000", "410", "51000"],
        ["2025-01", "邮件", "5000", "80000", "6000", "360", "25000"],
        ["2025-02", "搜索广告", "22000", "330000", "13000", "560", "72000"],
        ["2025-02", "短视频", "21000", "1050000", "20000", "450", "58000"],
        ["2025-02", "邮件", "5200", "85000", "6500", "390", "27000"],
    ],
    "cn_customers.csv": [
        ["customer_id", "province", "status"],
        ["C01", "江苏", "active"],
        ["C02", "广东", "active"],
        ["C03", "北京", "inactive"],
        ["C04", "广东", "active"],
        ["C05", "浙江", "active"],
        ["C06", "北京", "active"],
    ],
    "cn_orders.csv": [
        ["order_id", "customer_id", "order_date", "amount"],
        ["A01", "C01", "2025-01-02", "500"],
        ["A02", "C01", "2025-03-12", "300"],
        ["A03", "C02", "2025-02-08", "800"],
        ["A04", "C04", "2024-12-28", "900"],
        ["A05", "C05", "2025-07-16", "450"],
        ["A06", "C06", "2025-08-21", "1100"],
    ],
    "cn_inventory.csv": [
        ["sku", "category", "stock", "monthly_sales", "lead_days"],
        ["S01", "电子产品", "20", "80", "30"],
        ["S02", "电子产品", "200", "15", "45"],
        ["S03", "办公用品", "35", "60", "7"],
        ["S04", "办公用品", "500", "20", "14"],
        ["S05", "家具", "12", "8", "60"],
        ["S06", "家具", "90", "25", "40"],
    ],
}


SELF_CASES = [
    {
        "id": "self-cn-01",
        "query": "看看华东和华南这两年的销售趋势。",
        "tables": ["cn_sales.csv"],
        "gold": {
            "valid_chart_types": ["line"],
            "required_filters": ["region in 华东,华南"],
            "required_time_granularity": "year or month",
            "ambiguity": ["销售可指revenue、units或订单数", "两年需要结合数据范围解释"],
        },
    },
    {
        "id": "self-cn-02",
        "query": "各品类客单价对比一下，用柱状图。",
        "tables": ["cn_sales.csv"],
        "gold": {
            "chart_type": "bar",
            "group_by": ["category"],
            "derived_metric": "sum(revenue)/count(distinct order_id)",
            "risk": "同一订单可包含多行，不能用行数代替订单数",
        },
    },
    {
        "id": "self-cn-03",
        "query": "找出利润率最高的地区，并把各地区利润率画出来。",
        "tables": ["cn_sales.csv"],
        "gold": {
            "group_by": ["region"],
            "derived_metric": "(sum(revenue)-sum(cost))/sum(revenue)",
            "risk": "不能直接平均逐行利润率",
        },
    },
    {
        "id": "self-cn-04",
        "query": "哪个渠道投放效果最好？给我画个图。",
        "tables": ["cn_campaigns.csv"],
        "gold": {
            "ambiguity": ["效果可指ROAS、转化率、获客成本、点击率或覆盖量"],
            "valid_chart_types": ["bar", "scatter"],
            "must_record_assumption": True,
        },
    },
    {
        "id": "self-cn-05",
        "query": "统计2025年至少下过一单的活跃客户数，按省份画柱状图。",
        "tables": ["cn_customers.csv", "cn_orders.csv"],
        "gold": {
            "chart_type": "bar",
            "join": "customers.customer_id = orders.customer_id",
            "filter": "order_date in 2025",
            "group_by": ["province"],
            "aggregation": "count(distinct customer_id)",
            "risk": "一个客户多笔订单时不能重复计数",
        },
    },
    {
        "id": "self-cn-06",
        "query": "给我看看库存风险，重点标出最危险的商品。",
        "tables": ["cn_inventory.csv"],
        "gold": {
            "ambiguity": ["缺货风险、积压风险和交期风险定义不同"],
            "possible_metrics": ["stock/monthly_sales", "lead_days", "stock"],
            "must_record_assumption": True,
        },
    },
]


def write_rows(path: Path, rows: list[list[str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        csv.writer(handle).writerows(rows)


def build_self_cn(tables_dir: Path) -> list[dict[str, str]]:
    actual_paths = {}
    for filename, rows in SELF_TABLES.items():
        path = tables_dir / filename
        write_rows(path, rows)
        actual_paths[filename] = path
    output = []
    for case in SELF_CASES:
        contexts = [
            table_context(
                Path(filename).stem,
                f"data/pilot/tables/{filename}",
                actual_paths[filename],
            )
            for filename in case["tables"]
        ]
        output.append(
            base_row(
                sample_id=case["id"],
                dataset="Self-CN",
                stratum="real_query",
                query=case["query"],
                language="zh",
                tables=contexts,
                gold=case["gold"],
                source_version="self-cn-v1",
            )
        )
    return output


def write_inventory(path: Path, rows: list[dict[str, str]]) -> None:
    counts: dict[tuple[str, str], int] = {}
    for row in rows:
        key = (row["dataset"], row["stratum"])
        counts[key] = counts.get(key, 0) + 1
    lines = [
        "# Pilot 40 Inventory",
        "",
        f"实际样本数：{len(rows)}",
        "",
        "| 数据集 | 分层 | 数量 |",
        "|---|---|---:|",
    ]
    for (dataset, stratum), count in sorted(counts.items()):
        lines.append(f"| {dataset} | {stratum} | {count} |")
    lines.extend(["", "## 样本", "", "| ID | 来源 | 查询 |", "|---|---|---|"])
    for row in rows:
        query = row["query"].replace("|", "\\|").replace("\n", " ")
        lines.append(f"| {row['sample_id']} | {row['dataset']} | {query} |")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--viseval-root", type=Path, required=True)
    parser.add_argument("--nvbench-json", type=Path, required=True)
    parser.add_argument("--nvbench-databases", type=Path, required=True)
    parser.add_argument("--nvbench2-test", type=Path, required=True)
    parser.add_argument("--nvbench2-databases", type=Path, required=True)
    parser.add_argument("--text2vis-csv", type=Path, required=True)
    parser.add_argument("--output-root", type=Path, required=True)
    parser.add_argument("--temp-dir", type=Path, required=True)
    args = parser.parse_args()

    pilot_dir = args.output_root / "data" / "pilot"
    tables_dir = pilot_dir / "tables"
    tables_dir.mkdir(parents=True, exist_ok=True)
    args.temp_dir.mkdir(parents=True, exist_ok=True)

    rows = []
    rows.extend(build_viseval(args.viseval_root, tables_dir, "e31f904bce65"))
    rows.extend(
        build_robustness_pairs(
            args.nvbench_json,
            args.nvbench_databases,
            tables_dir,
            args.temp_dir,
            "544fbc218a2c",
        )
    )
    rows.extend(
        build_nvbench2(
            args.nvbench2_test,
            args.nvbench2_databases,
            tables_dir,
            args.temp_dir,
            "f664a45c4d82",
        )
    )
    rows.extend(build_text2vis(args.text2vis_csv, tables_dir, "hf-f065a8148c70"))
    rows.extend(build_self_cn(tables_dir))

    if len(rows) != 40:
        raise AssertionError(f"预计40例，实际{len(rows)}例")
    ids = [row["sample_id"] for row in rows]
    if len(ids) != len(set(ids)):
        raise AssertionError("sample_id不唯一")

    manifest = pilot_dir / "pilot_40.csv"
    with manifest.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDNAMES)
        writer.writeheader()
        writer.writerows(rows)
    write_inventory(pilot_dir / "pilot_40_inventory.md", rows)

    provenance = {
        "assembled_sample_count": len(rows),
        "sources": {
            "VisEval": {
                "repository": "https://github.com/microsoft/VisEval",
                "version": "e31f904bce65",
                "license": "MIT repository; dataset documented for research use",
            },
            "nvBench": {
                "repository": "https://github.com/TsinghuaDatabaseGroup/nvBench",
                "version": "544fbc218a2c",
                "license": "MIT",
                "usage": "four original tasks plus four method-inspired perturbations",
            },
            "nvBench-2.0": {
                "repository": "https://github.com/HKUSTDial/nvBench-2.0",
                "version": "f664a45c4d82",
                "license": "NEEDS_VERIFICATION_BEFORE_REDISTRIBUTION",
            },
            "Text2Vis": {
                "dataset": "https://huggingface.co/datasets/mizanurr/Text2Vis",
                "version": "f065a8148c70",
                "license": "MIT",
            },
            "Self-CN": {
                "version": "self-cn-v1",
                "license": "project-created",
            },
        },
        "warning": (
            "Robustness-Pairs follows nvBench-Rob perturbation ideas but is not "
            "the official nvBench-Rob dataset."
        ),
    }
    (pilot_dir / "SOURCE.json").write_text(
        json.dumps(provenance, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"已生成 {len(rows)} 例：{manifest}")


if __name__ == "__main__":
    main()
