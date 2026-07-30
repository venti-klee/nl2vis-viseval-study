#!/usr/bin/env python3
"""Prepare the complete official VisEval benchmark for reproducible API evaluation."""

from __future__ import annotations

import argparse
import csv
import json
import re
import shutil
from collections import Counter
from pathlib import Path
from typing import Any


def infer_type(values: list[str]) -> str:
    nonempty = [value.strip() for value in values if value and value.strip()]
    if not nonempty:
        return "nominal"
    numeric = 0
    for value in nonempty:
        try:
            float(value)
            numeric += 1
        except ValueError:
            pass
    if numeric == len(nonempty):
        return "quantitative"
    temporal_patterns = (
        re.compile(r"^\d{4}[-/]\d{1,2}[-/]\d{1,2}"),
        re.compile(r"^\d{1,2}[-/]\d{1,2}[-/]\d{2,4}"),
        re.compile(r"^\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}"),
    )
    temporal = sum(
        any(pattern.search(value) for pattern in temporal_patterns)
        for value in nonempty
    )
    if temporal / len(nonempty) >= 0.8:
        return "temporal"
    return "nominal"


def inspect_table(path: Path, table_name: str, sample_limit: int) -> dict[str, Any]:
    with path.open("r", encoding="utf-8-sig", newline="", errors="replace") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames:
            raise ValueError(f"missing CSV header: {path}")
        rows = list(reader)
    columns = [
        {
            "name": name,
            "type": infer_type([str(row.get(name, "")) for row in rows[:500]]),
        }
        for name in reader.fieldnames
    ]
    return {
        "name": table_name,
        "path": path.as_posix(),
        "columns": columns,
        "sample_rows": rows[:sample_limit],
        "row_count": len(rows),
        "file_bytes": path.stat().st_size,
    }


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--sample-rows", type=int, default=10)
    args = parser.parse_args()

    source = args.source.resolve()
    output = args.output.resolve()
    if output.exists():
        raise FileExistsError(f"refusing to overwrite: {output}")
    output.mkdir(parents=True)

    benchmark = json.loads((source / "visEval.json").read_text(encoding="utf-8"))
    single = json.loads((source / "visEval_single.json").read_text(encoding="utf-8"))
    multiple = json.loads((source / "visEval_multiple.json").read_text(encoding="utf-8"))
    db_tables = json.loads(
        (source / "databases/db_tables.json").read_text(encoding="utf-8")
    )
    single_ids = set(single)
    multiple_ids = set(multiple)
    if single_ids | multiple_ids != set(benchmark):
        raise ValueError("single/multiple partitions do not cover visEval.json exactly")

    shutil.copytree(source / "databases", output / "databases")
    shutil.copy2(source / "visEval.json", output / "official_visEval.json")
    shutil.copy2(source / "visEval_single.json", output / "official_visEval_single.json")
    shutil.copy2(
        source / "visEval_multiple.json",
        output / "official_visEval_multiple.json",
    )

    table_cache: dict[tuple[str, str], dict[str, Any]] = {}
    rows: list[dict[str, Any]] = []
    jsonl_rows: list[dict[str, Any]] = []
    chart_counts: Counter[str] = Counter()
    hardness_counts: Counter[str] = Counter()
    table_type_counts: Counter[str] = Counter()
    query_count_by_object: Counter[int] = Counter()
    missing_tables: list[dict[str, str]] = []
    query_meta_mismatches: list[dict[str, Any]] = []

    for object_id, item in benchmark.items():
        nl_queries = item["nl_queries"]
        query_meta = item["query_meta"]
        if len(nl_queries) != len(query_meta):
            query_meta_mismatches.append(
                {
                    "object_id": object_id,
                    "nl_query_count": len(nl_queries),
                    "query_meta_count": len(query_meta),
                    "resolution": "retain every NL query and use query_meta at the same index; ignore surplus metadata",
                }
            )
        if len(query_meta) < len(nl_queries):
            raise ValueError(f"query_meta missing for one or more queries: {object_id}")
        table_type = "single" if object_id in single_ids else "multiple"
        vql_tokens = item["vis_query"]["VQL"].lower().split()
        relevant_names = [
            name
            for name in db_tables[item["db_id"]]
            if name.lower() in vql_tokens
        ]
        if not relevant_names:
            raise ValueError(f"no relevant table found by official rule: {object_id}")

        tables = []
        for table_name in relevant_names:
            key = (item["db_id"], table_name)
            table_path = output / "databases" / item["db_id"] / f"{table_name}.csv"
            if not table_path.is_file():
                missing_tables.append(
                    {
                        "object_id": object_id,
                        "db_id": item["db_id"],
                        "table": table_name,
                    }
                )
                continue
            if key not in table_cache:
                inspected = inspect_table(table_path, table_name, args.sample_rows)
                inspected["path"] = str(
                    Path("data/viseval_full")
                    / "databases"
                    / item["db_id"]
                    / f"{table_name}.csv"
                ).replace("\\", "/")
                table_cache[key] = inspected
            tables.append(table_cache[key])
        if len(tables) != len(relevant_names):
            continue

        for query_index, query in enumerate(nl_queries):
            meta = query_meta[query_index]
            sample_id = f"viseval-{object_id}-q{query_index}"
            gold = {
                "object_id": object_id,
                "query_index": query_index,
                "source_sql": item["vis_query"]["data_part"]["sql_part"],
                "source_vql": item["vis_query"]["VQL"],
                "binning": item["vis_query"]["data_part"].get("binning", ""),
                "chart_type": item["chart"],
                "hardness": item["hardness"],
                "vis_obj": item["vis_obj"],
                "query_meta": meta,
                "irrelevant_tables": item.get("irrelevant_tables", []),
            }
            row = {
                "sample_id": sample_id,
                "dataset": "VisEval",
                "split": "official_full",
                "stratum": f"{table_type}_table",
                "query": query,
                "language": "en",
                "tables_json": json.dumps(tables, ensure_ascii=False),
                "gold_semantics_json": json.dumps(gold, ensure_ascii=False),
                "valid_interpretations_json": "[]",
                "answerable": "true",
                "perturbation_group_id": "",
                "ambiguity_group_id": "",
                "source_version": args.source_commit,
            }
            rows.append(row)
            jsonl_rows.append(
                {
                    **{key: value for key, value in row.items() if not key.endswith("_json")},
                    "tables": tables,
                    "gold_semantics": gold,
                    "valid_interpretations": [],
                }
            )
            chart_counts[item["chart"]] += 1
            hardness_counts[item["hardness"]] += 1
            table_type_counts[table_type] += 1
        query_count_by_object[len(nl_queries)] += 1

    if missing_tables:
        (output / "missing_tables.json").write_text(
            json.dumps(missing_tables, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        raise ValueError(f"missing {len(missing_tables)} referenced tables")
    if len(rows) != 2524:
        raise ValueError(f"expected 2524 NL-VIS pairs, got {len(rows)}")

    fieldnames = [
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
    with (output / "viseval_full_2524.csv").open(
        "w", encoding="utf-8-sig", newline=""
    ) as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=fieldnames,
            quoting=csv.QUOTE_ALL,
        )
        writer.writeheader()
        writer.writerows(rows)
    write_jsonl(output / "viseval_full_2524.jsonl", jsonl_rows)

    blind_rows = [
        {
            "sample_id": item["sample_id"],
            "dataset": item["dataset"],
            "split": item["split"],
            "stratum": item["stratum"],
            "query": item["query"],
            "language": item["language"],
            "tables": [
                {
                    "name": table["name"],
                    "path": table["path"],
                    "columns": table["columns"],
                    "row_count": table["row_count"],
                    "file_bytes": table["file_bytes"],
                }
                for table in item["tables"]
            ],
            "source_version": item["source_version"],
        }
        for item in jsonl_rows
    ]
    write_jsonl(output / "blind_input_2524.jsonl", blind_rows)

    inventory = {
        "dataset": "VisEval",
        "official_repository": "https://github.com/microsoft/VisEval",
        "source_commit": args.source_commit,
        "official_visualization_objects": len(benchmark),
        "official_nl_vis_pairs": len(rows),
        "used_databases": len({item["db_id"] for item in benchmark.values()}),
        "db_tables_metadata_keys": len(db_tables),
        "referenced_unique_tables": len(table_cache),
        "all_csv_files": len(list((output / "databases").rglob("*.csv"))),
        "chart_counts": dict(sorted(chart_counts.items())),
        "hardness_counts": dict(sorted(hardness_counts.items())),
        "table_type_counts": dict(sorted(table_type_counts.items())),
        "nl_queries_per_visualization_object": {
            str(key): value for key, value in sorted(query_count_by_object.items())
        },
        "official_irrelevant_tables_included": False,
        "sample_rows_per_table": args.sample_rows,
        "query_meta_mismatches": query_meta_mismatches,
        "preparation_notes": [
            "All 2,524 NL queries are retained; no deduplication by visualization object.",
            "Relevant tables follow the official Dataset.__get_tables token-matching rule.",
            "Blind input excludes SQL, VQL, expected series, chart type, and answer metadata.",
        ],
    }
    (output / "INVENTORY.json").write_text(
        json.dumps(inventory, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(inventory, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
