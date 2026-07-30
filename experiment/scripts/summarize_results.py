#!/usr/bin/env python3
"""Summarize manually verified annotations without external dependencies."""

from __future__ import annotations

import argparse
import csv
from collections import Counter, defaultdict
from pathlib import Path


TRUE_VALUES = {"1", "true", "yes", "y"}


def is_true(value: str) -> bool:
    return value.strip().lower() in TRUE_VALUES


def pct(numerator: int, denominator: int) -> str:
    return "NA" if denominator == 0 else f"{100 * numerator / denominator:.2f}%"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--annotations", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    with args.annotations.open("r", encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    if not rows:
        raise ValueError("标注文件为空")

    by_model: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in rows:
        by_model[row["model"]].append(row)

    lines = ["# Direct LLM NL2VIS 实验汇总", "", f"已标注生成次数：{len(rows)}", ""]
    lines.extend([
        "| 模型 | JSON | Schema | 编译 | 渲染 | 语义 | 视觉 | 边界识别 | 静默错误 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for model, items in sorted(by_model.items()):
        total = len(items)
        lines.append(
            "| {model} | {json_rate} | {schema_rate} | {compile_rate} | "
            "{render_rate} | {semantic_rate} | {visual_rate} | {boundary_rate} | "
            "{silent_rate} |".format(
                model=model,
                json_rate=pct(sum(is_true(x["json_pass"]) for x in items), total),
                schema_rate=pct(sum(is_true(x["schema_pass"]) for x in items), total),
                compile_rate=pct(sum(is_true(x["compile_pass"]) for x in items), total),
                render_rate=pct(sum(is_true(x["render_pass"]) for x in items), total),
                semantic_rate=pct(sum(is_true(x["semantic_pass"]) for x in items), total),
                visual_rate=pct(sum(is_true(x["visual_pass"]) for x in items), total),
                boundary_rate=pct(sum(is_true(x["boundary_correct"]) for x in items), total),
                silent_rate=pct(sum(is_true(x["silent_error"]) for x in items), total),
            )
        )

    error_counts = Counter(row["primary_error"] for row in rows if row["primary_error"].strip())
    lines.extend(["", "## 主错误分布", "", "| 错误 | 数量 |", "|---|---:|"])
    for error, count in error_counts.most_common():
        lines.append(f"| {error} | {count} |")

    severity_counts = Counter(row["severity"] for row in rows)
    lines.extend(["", "## 严重程度", "", "| 等级 | 数量 |", "|---|---:|"])
    for severity in ["S0", "S1", "S2", "S3", "S4"]:
        lines.append(f"| {severity} | {severity_counts[severity]} |")

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"已写入：{args.output}")


if __name__ == "__main__":
    main()
