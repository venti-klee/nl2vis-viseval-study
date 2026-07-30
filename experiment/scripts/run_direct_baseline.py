#!/usr/bin/env python3
"""Run a reproducible single-turn OpenAI-compatible NL2VIS baseline."""

from __future__ import annotations

import argparse
import collections
import concurrent.futures
import csv
import hashlib
import json
import os
import time
import urllib.error
import urllib.request
import uuid
from functools import lru_cache
from pathlib import Path
from typing import Any


def summarize_rows(
    rows: list[dict[str, str]],
    columns: list[dict[str, str]],
) -> dict[str, Any]:
    column_summaries = []
    potential_keys = []
    for column in columns:
        name = column["name"]
        kind = column.get("type", "unknown")
        raw_values = [row.get(name, "") for row in rows]
        values = [value for value in raw_values if value not in ("", None)]
        distinct_values = list(dict.fromkeys(values))
        summary: dict[str, Any] = {
            "name": name,
            "declared_type": kind,
            "non_null_count": len(values),
            "null_count": len(raw_values) - len(values),
            "distinct_count": len(set(values)),
            "sample_values": distinct_values[:5],
        }
        if values and len(set(values)) == len(rows):
            potential_keys.append(name)
        if kind == "quantitative":
            numbers = []
            for value in values:
                try:
                    numbers.append(float(value))
                except (TypeError, ValueError):
                    pass
            if numbers:
                summary["min"] = min(numbers)
                summary["max"] = max(numbers)
                summary["mean"] = sum(numbers) / len(numbers)
        elif kind == "temporal" and values:
            summary["min_lexical"] = min(values)
            summary["max_lexical"] = max(values)
        elif values:
            frequencies: dict[str, int] = {}
            for value in values:
                frequencies[value] = frequencies.get(value, 0) + 1
            summary["top_values"] = sorted(
                frequencies.items(), key=lambda item: (-item[1], item[0])
            )[:5]
        column_summaries.append(summary)
    return {
        "row_count": len(rows),
        "column_count": len(columns),
        "potential_key_columns": potential_keys,
        "columns": column_summaries,
    }


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


@lru_cache(maxsize=1024)
def load_csv_rows(path_text: str) -> tuple[dict[str, str], ...]:
    path = Path(path_text)
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return tuple(csv.DictReader(handle))


def table_context(
    row: dict[str, str],
    max_rows: int,
    input_condition: str,
    project_root: Path,
) -> tuple[list[dict[str, Any]], int, int]:
    tables = json.loads(row["tables_json"])
    total_rows = 0
    total_bytes = 0
    for table in tables:
        table.pop("path", None)
        sample_rows = table.pop("sample_rows", [])
        if input_condition == "sample_rows":
            table["sample_rows"] = sample_rows[:max_rows]
        elif input_condition in ("full_data", "summary_full_data"):
            source_table = next(
                item
                for item in json.loads(row["tables_json"])
                if item["name"] == table["name"]
            )
            path = project_root / source_table["path"]
            total_bytes += path.stat().st_size
            rows = list(load_csv_rows(str(path.resolve())))
            if input_condition == "summary_full_data":
                table["table_summary"] = summarize_rows(
                    rows, table.get("columns", [])
                )
            table["rows"] = rows
            total_rows += len(rows)
        elif input_condition != "schema_only":
            raise ValueError(f"unsupported input condition: {input_condition}")
    return tables, total_rows, total_bytes


def render_prompt(
    template: str,
    row: dict[str, str],
    max_rows: int,
    input_condition: str,
    project_root: Path,
) -> tuple[str, int, int]:
    tables, total_rows, total_bytes = table_context(
        row, max_rows, input_condition, project_root
    )
    prompt = (
        template.replace("{{QUERY}}", row["query"])
        .replace("{{TABLE_CONTEXT}}", json.dumps(tables, ensure_ascii=False, indent=2))
    )
    return prompt, total_rows, total_bytes


def call_api(
    config: dict[str, Any], prompt: str
) -> tuple[dict[str, Any], float, int]:
    api_key = os.environ.get(config["api_key_env"])
    if not api_key:
        raise RuntimeError(f"缺少环境变量：{config['api_key_env']}")
    url = config["base_url"].rstrip("/") + "/chat/completions"
    body = {
        "model": config["model"],
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": config.get("max_tokens", 4096),
    }
    if config.get("thinking"):
        body["thinking"] = config["thinking"]
    if config.get("reasoning_effort"):
        body["reasoning_effort"] = config["reasoning_effort"]
    if config.get("response_format"):
        body["response_format"] = config["response_format"]
    if not (
        isinstance(config.get("thinking"), dict)
        and config["thinking"].get("type") == "enabled"
    ):
        body["temperature"] = config.get("temperature", 0)

    started = time.perf_counter()
    max_retries = int(config.get("transport_retries", 3))
    for attempt in range(1, max_retries + 2):
        request = urllib.request.Request(
            url,
            data=json.dumps(body).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(
                request, timeout=config.get("timeout_seconds", 120)
            ) as response:
                payload = json.loads(response.read().decode("utf-8"))
            return payload, time.perf_counter() - started, attempt
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            retryable = exc.code in {408, 409, 429} or 500 <= exc.code < 600
            if not retryable or attempt > max_retries:
                raise RuntimeError(f"HTTP {exc.code}: {detail}") from exc
        except (urllib.error.URLError, TimeoutError) as exc:
            if attempt > max_retries:
                raise RuntimeError(f"transport error after {attempt} attempts: {exc}") from exc
        time.sleep(min(2 ** (attempt - 1), 20))
    raise RuntimeError("unreachable retry state")


def parse_content(payload: dict[str, Any]) -> tuple[str, dict[str, Any] | None, str | None]:
    content = payload["choices"][0]["message"]["content"]
    try:
        parsed = json.loads(content)
        return content, parsed, None
    except json.JSONDecodeError as exc:
        return content, None, str(exc)


def generate_record(
    row: dict[str, str],
    repetition: int,
    config: dict[str, Any],
    template: str,
    template_hash: str,
    input_condition: str,
    project_root: Path,
) -> dict[str, Any]:
    run_id = str(uuid.uuid4())
    prompt, full_data_rows, full_data_bytes = render_prompt(
        template,
        row,
        int(config.get("table_sample_rows", 10)),
        input_condition,
        project_root,
    )
    record: dict[str, Any] = {
        "run_id": run_id,
        "sample_id": row["sample_id"],
        "dataset": row["dataset"],
        "stratum": row["stratum"],
        "model": config["model"],
        "provider": config["provider"],
        "repetition": repetition,
        "temperature": config.get("temperature", 0),
        "thinking": config.get("thinking"),
        "reasoning_effort": config.get("reasoning_effort"),
        "input_condition": input_condition,
        "prompt_template_sha256": template_hash,
        "prompt_sha256": hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
        "prompt_chars": len(prompt),
        "full_data_rows": full_data_rows,
        "full_data_bytes": full_data_bytes,
        "started_at_unix": time.time(),
    }
    try:
        payload, latency, api_attempts = call_api(config, prompt)
        raw_content, parsed, parse_error = parse_content(payload)
        record.update(
            {
                "status": "succeeded",
                "latency_seconds": latency,
                "api_attempts": api_attempts,
                "usage": payload.get("usage", {}),
                "response_id": payload.get("id"),
                "response_model": payload.get("model"),
                "system_fingerprint": payload.get("system_fingerprint"),
                "finish_reason": (payload.get("choices") or [{}])[0].get("finish_reason"),
                "raw_content": raw_content,
                "parsed_output": parsed,
                "parse_error": parse_error,
            }
        )
    except Exception as exc:  # Preserve failures as experimental evidence.
        record.update({"status": "failed", "error": repr(exc)})
    return record


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--input-condition",
        choices=("sample_rows", "schema_only", "full_data", "summary_full_data"),
        default="sample_rows",
        help="Control whether the prompt includes sample rows, schema only, every CSV row, or a deterministic table summary plus every row.",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=1,
        help="独立请求的并发数；不改变每条样本的单轮Direct基线定义",
    )
    parser.add_argument(
        "--resume",
        action="store_true",
        help="若输出已存在，跳过其中已有的 sample_id + repetition",
    )
    parser.add_argument(
        "--max-samples",
        type=int,
        help="仅运行 manifest 前 N 条，用于预检；正式全量实验不要设置",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="只渲染并检查全部提示词，不读取API Key或发送请求",
    )
    parser.add_argument(
        "--dry-run-report",
        type=Path,
        help="可选：保存每条样例的提示词字符数、完整数据行数和字节数 JSONL",
    )
    args = parser.parse_args()

    config = load_json(args.config)
    if not args.dry_run and config["model"].startswith("REPLACE_"):
        raise ValueError("请在配置中填写完整、固定的模型 ID")
    prompt_path = Path(config["prompt_path"])
    if not prompt_path.is_absolute():
        prompt_path = args.config.parent.parent / prompt_path
    template = prompt_path.read_text(encoding="utf-8")
    template_hash = hashlib.sha256(template.encode("utf-8")).hexdigest()
    project_root = args.manifest.parents[2]

    with args.manifest.open("r", encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    if args.max_samples is not None:
        if args.max_samples <= 0:
            raise ValueError("--max-samples 必须大于0")
        rows = rows[: args.max_samples]
    if args.dry_run:
        dry_records = []
        for row in rows:
            prompt, full_data_rows, full_data_bytes = render_prompt(
                template,
                row,
                int(config.get("table_sample_rows", 10)),
                args.input_condition,
                project_root,
            )
            dry_records.append(
                {
                    "sample_id": row["sample_id"],
                    "stratum": row["stratum"],
                    "input_condition": args.input_condition,
                    "prompt_chars": len(prompt),
                    "estimated_tokens_at_0_3_per_char": round(len(prompt) * 0.3),
                    "full_data_rows": full_data_rows,
                    "full_data_bytes": full_data_bytes,
                }
            )
        prompt_lengths = [record["prompt_chars"] for record in dry_records]
        if not rows:
            raise ValueError("manifest为空")
        if args.dry_run_report:
            args.dry_run_report.parent.mkdir(parents=True, exist_ok=True)
            with args.dry_run_report.open("w", encoding="utf-8") as handle:
                for record in dry_records:
                    handle.write(json.dumps(record, ensure_ascii=False) + "\n")
        print(
            f"dry-run通过：{len(rows)}例，"
            f"提示词字符数 min={min(prompt_lengths)}, "
            f"max={max(prompt_lengths)}, "
            f"avg={sum(prompt_lengths) / len(prompt_lengths):.1f}"
        )
        return
    args.output.parent.mkdir(parents=True, exist_ok=True)
    completed: set[tuple[str, int]] = set()
    if args.output.exists():
        if not args.resume:
            raise FileExistsError(
                f"输出已存在：{args.output}；使用 --resume 续跑，或选择新输出路径"
            )
        with args.output.open("r", encoding="utf-8-sig") as existing:
            for line in existing:
                if not line.strip():
                    continue
                record = json.loads(line)
                completed.add(
                    (record["sample_id"], int(record.get("repetition", 1)))
                )

    tasks = [
        (row, repetition)
        for row in rows
        for repetition in range(1, int(config.get("repetitions", 3)) + 1)
        if (row["sample_id"], repetition) not in completed
    ]
    print(
        f"计划请求={len(tasks)}，已完成并跳过={len(completed)}，workers={max(1, args.workers)}",
        flush=True,
    )
    with args.output.open("a", encoding="utf-8") as output:
        with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
            futures = {
                pool.submit(
                    generate_record,
                    row,
                    repetition,
                    config,
                    template,
                    template_hash,
                    args.input_condition,
                    project_root,
                ): (row["sample_id"], repetition)
                for row, repetition in tasks
            }
            for future in concurrent.futures.as_completed(futures):
                sample_id, repetition = futures[future]
                try:
                    record = future.result()
                except BaseException as exc:
                    # A worker failure must remain visible in the experimental
                    # record instead of silently reducing the denominator.
                    record = {
                        "run_id": str(uuid.uuid4()),
                        "sample_id": sample_id,
                        "repetition": repetition,
                        "model": config["model"],
                        "provider": config["provider"],
                        "input_condition": args.input_condition,
                        "status": "failed",
                        "error": f"uncaught_worker_error: {exc!r}",
                    }
                output.write(json.dumps(record, ensure_ascii=False) + "\n")
                output.flush()
                print(sample_id, repetition, record["status"], flush=True)

    expected = {
        (row["sample_id"], repetition)
        for row in rows
        for repetition in range(1, int(config.get("repetitions", 3)) + 1)
    }
    observed: list[tuple[str, int]] = []
    with args.output.open("r", encoding="utf-8-sig") as result_file:
        for line_number, line in enumerate(result_file, start=1):
            if not line.strip():
                continue
            try:
                result = json.loads(line)
            except json.JSONDecodeError as exc:
                raise RuntimeError(
                    f"结果 JSONL 第 {line_number} 行损坏: {exc}"
                ) from exc
            observed.append(
                (result["sample_id"], int(result.get("repetition", 1)))
            )
    observed_set = set(observed)
    missing = sorted(expected - observed_set)
    duplicates = sorted(
        key for key, count in collections.Counter(observed).items() if count > 1
    )
    if missing or duplicates:
        raise RuntimeError(
            f"实验结果完整性检查失败：missing={missing[:20]} "
            f"duplicates={duplicates[:20]}"
        )
    print(f"结果完整性检查通过：{len(expected)} / {len(expected)}", flush=True)


if __name__ == "__main__":
    main()
