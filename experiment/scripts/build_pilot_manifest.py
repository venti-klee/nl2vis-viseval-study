#!/usr/bin/env python3
"""Create a stratified pilot manifest without silently changing quotas."""

from __future__ import annotations

import argparse
import csv
import random
from collections import defaultdict
from pathlib import Path


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def select_rows(
    candidates: list[dict[str, str]],
    target: int,
    group_column: str,
    rng: random.Random,
) -> list[dict[str, str]]:
    if not group_column:
        if len(candidates) < target:
            raise ValueError(f"样本不足：需要 {target}，实际 {len(candidates)}")
        return rng.sample(candidates, target)

    groups: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in candidates:
        group_id = row.get(group_column, "").strip()
        if not group_id:
            raise ValueError(f"分组抽样要求字段 {group_column} 非空，样本 {row.get('sample_id')}")
        groups[group_id].append(row)

    group_items = list(groups.items())
    rng.shuffle(group_items)
    selected: list[dict[str, str]] = []
    for _, rows in group_items:
        if len(selected) >= target:
            break
        selected.extend(rows)
    if len(selected) < target:
        raise ValueError(f"完整分组样本不足：需要至少 {target}，实际 {len(selected)}")
    return selected


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=20260726)
    args = parser.parse_args()

    rows = read_csv(args.manifest)
    plan = read_csv(args.plan)
    rng = random.Random(args.seed)
    selected: list[dict[str, str]] = []
    seen_ids: set[str] = set()

    for item in plan:
        dataset = item["dataset"]
        stratum = item["stratum"]
        target = int(item["target_count"])
        group_column = item.get("group_column", "").strip()
        candidates = [
            row for row in rows
            if row.get("dataset") == dataset and row.get("stratum") == stratum
        ]
        picked = select_rows(candidates, target, group_column, rng)
        for row in picked:
            sample_id = row["sample_id"]
            if sample_id in seen_ids:
                raise ValueError(f"sample_id 重复进入抽样结果：{sample_id}")
            seen_ids.add(sample_id)
            selected.append(row)

    if not selected:
        raise ValueError("没有抽到任何样本")

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(selected[0].keys()))
        writer.writeheader()
        writer.writerows(selected)

    print(f"已写入 {len(selected)} 条记录：{args.output}")


if __name__ == "__main__":
    main()

