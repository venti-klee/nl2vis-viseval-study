#!/usr/bin/env python3
"""Apply VisEval chart/data checks to Vega-Lite runtime mark extraction.

The official SVG deconstructor does not understand Vega SVG structure. This adapter
keeps the official chart_check and data_check functions unchanged and replaces only
the deconstruction stage with extracted Vega runtime mark tuples.
"""

from __future__ import annotations

import argparse
import csv
import importlib
import json
import sys
import types
from collections import Counter, defaultdict
from pathlib import Path


def load_official_checks(viseval_root: Path):
    package_root = viseval_root / "viseval"
    package = types.ModuleType("viseval")
    package.__path__ = [str(package_root)]
    sys.modules["viseval"] = package
    check_package = types.ModuleType("viseval.check")
    check_package.__path__ = [str(package_root / "check")]
    sys.modules["viseval.check"] = check_package
    chart_module = importlib.import_module("viseval.check.chart_check")
    data_module = importlib.import_module("viseval.check.data_check")
    return (
        chart_module.chart_check,
        data_module.data_check,
        data_module.parse_time_to_timestamp,
    )


def normalize_value(value, value_type: str, parse_time_to_timestamp):
    if value is None:
        raise ValueError("missing runtime channel value")
    if value_type == "quantitative":
        try:
            return float(value)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"non-numeric runtime value: {value!r}") from exc
    if value_type == "temporal":
        if isinstance(value, (int, float)):
            return float(value)
        timestamp = parse_time_to_timestamp(value)
        if timestamp is None:
            raise ValueError(f"unparseable temporal runtime value: {value!r}")
        return timestamp
    return str(value)


def comparable(value):
    try:
        return (0, float(value))
    except (TypeError, ValueError):
        return (1, str(value).strip().lower())


def monotonic(values, order: str) -> bool:
    if len(values) <= 1:
        return True
    if order == "ascending":
        return all(values[index] <= values[index + 1] for index in range(len(values) - 1))
    if order == "descending":
        return all(values[index] >= values[index + 1] for index in range(len(values) - 1))
    return False


def evaluate_order_adapter(
    data: list[dict],
    encoding: dict,
    order: dict | None,
    sort_by: str | None,
):
    if order is None:
        return True, "No gold sort constraint."
    channel = order.get("channel")
    direction = order.get("order")
    if channel not in {"x", "y"} or direction not in {"ascending", "descending"}:
        return None, "Unsupported gold sort form."
    if not data:
        return False, "No visible marks for order evaluation."

    if sort_by == "axis":
        grouped: dict[object, list[float]] = defaultdict(list)
        for datum in data:
            value = datum.get(f"field_{channel}")
            position = datum.get(f"_screen_{channel}")
            if value is not None and isinstance(position, (int, float)):
                grouped[value].append(float(position))
        if not grouped:
            return False, f"No visible {channel} values with screen positions."
        pairs = [
            (value, sum(positions) / len(positions))
            for value, positions in grouped.items()
        ]
        channel_type = encoding.get(channel, {}).get("type", "nominal")
        if channel == "y" and channel_type in {"quantitative", "temporal"}:
            pairs.sort(key=lambda item: item[1], reverse=True)
        else:
            pairs.sort(key=lambda item: item[1])
        values = [comparable(item[0]) for item in pairs]
        passed = monotonic(values, direction)
        return passed, f"Axis order from visible {channel} positions: {values[:20]}"

    if sort_by == "field":
        category_channel = "y" if channel == "x" else "x"
        grouped_metrics: dict[object, list[float]] = defaultdict(list)
        grouped_positions: dict[object, list[float]] = defaultdict(list)
        for datum in data:
            category = datum.get(f"field_{category_channel}")
            metric = datum.get(f"field_{channel}")
            position = datum.get(f"_screen_{category_channel}")
            try:
                metric_number = float(metric)
            except (TypeError, ValueError):
                continue
            if category is not None and isinstance(position, (int, float)):
                grouped_metrics[category].append(metric_number)
                grouped_positions[category].append(float(position))
        if not grouped_metrics:
            return False, "No category/metric pairs for field-order evaluation."
        rows = []
        for category, metrics in grouped_metrics.items():
            positions = grouped_positions[category]
            rows.append(
                (
                    category,
                    sum(metrics),
                    sum(positions) / len(positions),
                )
            )
        rows.sort(key=lambda item: item[2])
        values = [row[1] for row in rows]
        passed = monotonic(values, direction)
        return passed, f"Field order from visible marks: {values[:20]}"

    return None, f"Unsupported sort_by metadata: {sort_by!r}"


KNOWN_BENCHMARK_RISKS = {
    "viseval-611-q0",
    "viseval-612-q0",
    "viseval-611-q1",
    "viseval-612-q1",
    "viseval-1277-q0",
    "viseval-1288-q0",
    "viseval-1277-q1",
    "viseval-1288-q1",
    "viseval-293-q0",
    "viseval-4008-q0",
}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--extraction", type=Path, required=True)
    parser.add_argument("--viseval-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--summary", type=Path, required=True)
    args = parser.parse_args()
    chart_check, data_check, parse_time_to_timestamp = load_official_checks(
        args.viseval_root.resolve()
    )

    with args.manifest.open("r", encoding="utf-8-sig", newline="") as handle:
        manifest = {row["sample_id"]: row for row in csv.DictReader(handle)}
    extraction = {
        item["sample_id"]: item
        for item in (
            json.loads(line)
            for line in args.extraction.read_text(encoding="utf-8-sig").splitlines()
            if line.strip()
        )
    }

    results = []
    totals = Counter()
    adapter_error_counts = Counter()
    strata: dict[str, Counter] = defaultdict(Counter)
    charts: dict[str, Counter] = defaultdict(Counter)
    hardness: dict[str, Counter] = defaultdict(Counter)
    for sample_id, row in manifest.items():
        gold = json.loads(row["gold_semantics_json"])
        item = extraction[sample_id]
        result = {
            "sample_id": sample_id,
            "adapter": "vega_runtime_marks_to_official_viseval_chart_and_data_checks_v1",
            "applicable": item["extraction_pass"] is True and not item["truncated"],
            "benchmark_risk": sample_id in KNOWN_BENCHMARK_RISKS,
            "predicted_chart_type": item["predicted_chart_type"],
            "gold_chart_type": gold["chart_type"],
            "chart_type_pass": None,
            "chart_type_rationale": None,
            "data_pass": None,
            "data_rationale": None,
            "order_pass": None,
            "order_rationale": None,
            "legality_pass": None,
            "adapter_error": None,
        }
        if result["applicable"]:
            adapted_data = []
            normalization_error = None
            for datum in item["data"]:
                adapted = dict(datum)
                try:
                    if item["mark"] == "arc":
                        adapted["field_fill"] = str(adapted["field_fill"])
                        adapted["field_theta"] = float(adapted["field_theta"])
                    else:
                        for channel in ("x", "y"):
                            value_type = item["encoding"].get(channel, {}).get(
                                "type", "nominal"
                            )
                            raw_value = adapted.get(f"field_{channel}")
                            normalized_value = normalize_value(
                                raw_value, value_type, parse_time_to_timestamp
                            )
                            if value_type == "temporal":
                                adapted[f"field_{channel}"] = str(raw_value)
                                adapted[f"field_{channel}_origin"] = normalized_value
                            else:
                                adapted[f"field_{channel}"] = normalized_value
                        if "field_classify" in adapted:
                            adapted["field_classify"] = str(
                                adapted["field_classify"]
                            )
                except (KeyError, TypeError, ValueError) as exc:
                    normalization_error = str(exc)
                    break
                if "field_classify" in adapted:
                    for alias in ("field_color", "field_fill", "field_stroke"):
                        adapted[alias] = adapted["field_classify"]
                adapted_data.append(adapted)
            chart_info = {
                "chart": item["predicted_chart_type"],
                "mark": item["mark"],
                "encoding": item["encoding"],
                "data": adapted_data,
            }
            try:
                chart_answer, chart_rationale = chart_check(
                    chart_info,
                    gold["chart_type"],
                    bool(gold["query_meta"].get("stacked_bar", False)),
                )
                result["chart_type_pass"] = bool(chart_answer)
                result["chart_type_rationale"] = chart_rationale
                if normalization_error:
                    result["data_pass"] = False
                    result["data_rationale"] = (
                        "Vega runtime channel normalization failed: "
                        + normalization_error
                    )
                else:
                    data_answer, data_rationale = data_check(
                        chart_info,
                        gold["vis_obj"],
                        gold["query_meta"].get("channel_specified", []),
                    )
                    result["data_pass"] = bool(data_answer)
                    result["data_rationale"] = data_rationale
                if result["data_pass"] is True:
                    order_answer, order_rationale = evaluate_order_adapter(
                        adapted_data,
                        item["encoding"],
                        gold["vis_obj"].get("sort"),
                        gold["query_meta"].get("sort_by"),
                    )
                    result["order_pass"] = order_answer
                    result["order_rationale"] = order_rationale
                elif gold["vis_obj"].get("sort") is None:
                    result["order_pass"] = True
                    result["order_rationale"] = "No gold sort constraint."
            except Exception as exc:
                result["adapter_error"] = repr(exc)
                adapter_error_counts[repr(exc)] += 1
        result["legality_pass"] = (
            result["chart_type_pass"] is True
            and result["data_pass"] is True
            and result["order_pass"] is True
        )

        totals["total"] += 1
        totals["applicable"] += int(result["applicable"])
        totals["chart_type_pass"] += int(result["chart_type_pass"] is True)
        totals["data_pass"] += int(result["data_pass"] is True)
        totals["chart_and_data_pass"] += int(
            result["chart_type_pass"] is True and result["data_pass"] is True
        )
        totals["order_pass"] += int(result["order_pass"] is True)
        totals["legality_pass"] += int(result["legality_pass"] is True)
        totals["adapter_errors"] += int(result["adapter_error"] is not None)
        totals["benchmark_risks"] += int(result["benchmark_risk"])
        for bucket in (
            strata[row["stratum"]],
            charts[gold["chart_type"]],
            hardness[gold["hardness"]],
        ):
            bucket["total"] += 1
            bucket["applicable"] += int(result["applicable"])
            bucket["chart_type_pass"] += int(result["chart_type_pass"] is True)
            bucket["data_pass"] += int(result["data_pass"] is True)
            bucket["chart_and_data_pass"] += int(
                result["chart_type_pass"] is True and result["data_pass"] is True
            )
            bucket["order_pass"] += int(result["order_pass"] is True)
            bucket["legality_pass"] += int(result["legality_pass"] is True)
        results.append(result)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8") as handle:
        for result in results:
            handle.write(json.dumps(result, ensure_ascii=False) + "\n")
    summary = {
        "method": {
            "official_functions_reused_without_modification": [
                "viseval.check.chart_check.chart_check",
                "viseval.check.data_check.data_check",
            ],
            "replaced_stage": "official SVG deconstruction",
            "replacement": "Vega runtime role=mark datum extraction",
            "order_check": (
                "Vega-specific v2 adapter using visible mark screen order; "
                "official order_check cannot run without SVG-deconstructed scales"
            ),
            "warning": (
                "chart and data reuse official checks; order is an adapter "
                "implementation and must be reported separately"
            ),
        },
        "totals": dict(totals),
        "adapter_error_counts": dict(adapter_error_counts.most_common()),
        "by_table_stratum": {key: dict(value) for key, value in sorted(strata.items())},
        "by_chart_type": {key: dict(value) for key, value in sorted(charts.items())},
        "by_hardness": {key: dict(value) for key, value in sorted(hardness.items())},
    }
    args.summary.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
