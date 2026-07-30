#!/usr/bin/env python3
"""Validate an exported NL2VIS system evaluation bundle."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    records = []
    for line_number, line in enumerate(
        path.read_text(encoding="utf-8-sig").splitlines(), start=1
    ):
        if not line.strip():
            continue
        try:
            records.append(json.loads(line))
        except json.JSONDecodeError as exc:
            raise ValueError(f"{path}:{line_number}: {exc}") from exc
    return records


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("bundle", type=Path)
    args = parser.parse_args()
    root = args.bundle.resolve()
    manifest = read_json(root / "MANIFEST.json")
    discovery = read_jsonl(root / "inputs/discovery_40.jsonl")
    evaluated = read_jsonl(root / "inputs/evaluated_20.jsonl")
    ablation = read_jsonl(root / "inputs/ablation_15.jsonl")
    conditions = read_jsonl(root / "inputs/ablation_conditions_15.jsonl")
    gold = read_jsonl(root / "references/gold_40.jsonl")
    oracles = read_json(root / "references/oracles_20.json")

    expected = manifest["counts"]
    assert len(discovery) == expected["discovery_cases"] == 40
    assert len(evaluated) == expected["evaluated_cases"] == 20
    assert len(ablation) == len(conditions) == expected["ablation_cases"] == 15
    assert len(gold) == 40
    assert len(oracles) == expected["reference_oracles"] == 20

    discovery_ids = {record["sample_id"] for record in discovery}
    evaluated_ids = {record["sample_id"] for record in evaluated}
    ablation_ids = {record["sample_id"] for record in ablation}
    assert len(discovery_ids) == 40
    assert evaluated_ids <= discovery_ids
    assert ablation_ids <= evaluated_ids
    assert {record["sample_id"] for record in gold} == discovery_ids
    assert {record["id"] for record in oracles} == evaluated_ids
    assert {record["sample_id"] for record in conditions} == ablation_ids

    forbidden_blind_keys = {
        "gold_semantics",
        "valid_interpretations",
        "answerable",
        "answerability_expected",
        "reference",
        "oracle",
        "expected_answer",
    }
    for record in discovery:
        assert not (forbidden_blind_keys & record.keys()), record["sample_id"]
        for table in record["tables"]:
            assert (root / "inputs" / table["file"]).is_file(), table["file"]

    for oracle in oracles:
        if oracle.get("chartPath"):
            assert (
                root / "references/charts" / Path(oracle["chartPath"]).name
            ).is_file()
        for candidate in oracle.get("candidateVisuals", []):
            assert (
                root / "references/charts" / Path(candidate["chartPath"]).name
            ).is_file()

    checksum_path = root / "SHA256SUMS.txt"
    checksum_count = 0
    for line in checksum_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        expected_hash, relative = line.split("  ", maxsplit=1)
        target = root / relative
        assert target.is_file(), relative
        assert sha256(target) == expected_hash, relative
        checksum_count += 1

    print(
        json.dumps(
            {
                "status": "valid",
                "bundle": str(root),
                "discovery_cases": len(discovery),
                "evaluated_cases": len(evaluated),
                "ablation_cases": len(ablation),
                "tables": len(list((root / "inputs/tables").glob("*.csv"))),
                "oracles": len(oracles),
                "checked_files": checksum_count,
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
