#!/usr/bin/env python3
"""Collect anonymized DianDa usability-study records and summarize them.

The script never invents participants. Records are entered by a human after a
real session. It rejects direct identifiers and stores only pseudonymous IDs.
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
import uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PATH = ROOT / "docs" / "user-study-records.json"
TASKS = {"A", "B", "C", "D", "E"}
ROLES = {"owner", "staff", "customer", "reviewer", "other"}
DIRECT_IDENTIFIERS = [
    (re.compile(r"1[3-9]\d{9}"), "phone"),
    (re.compile(r"\b\d{17}[\dXx]\b"), "national_id"),
    (re.compile(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}"), "email"),
]


def reject_identifiers(value: str) -> None:
    for pattern, label in DIRECT_IDENTIFIERS:
        if pattern.search(value):
            raise ValueError(f"记录包含疑似{label}，请删除后再提交")


def clean_text(value: str, max_length: int = 500) -> str:
    value = value.strip()
    if len(value) > max_length:
        raise ValueError(f"文本超过{max_length}字符")
    reject_identifiers(value)
    return value


def load_records(path: Path) -> list[dict]:
    if not path.exists():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise ValueError("记录文件必须是JSON数组")
    return data


def summarize(records: list[dict]) -> dict:
    tasks: dict[str, list[dict]] = {task: [] for task in TASKS}
    for record in records:
        for task in record.get("tasks", []):
            code = task.get("task")
            if code in tasks:
                tasks[code].append(task)
    result: dict[str, object] = {"participants": len({r["participant_id"] for r in records}), "records": len(records), "tasks": {}}
    for code, rows in tasks.items():
        if not rows:
            continue
        successful = [row for row in rows if row.get("completed") is True]
        durations = [row["duration_seconds"] for row in successful if isinstance(row.get("duration_seconds"), (int, float))]
        result["tasks"][code] = {
            "attempts": len(rows),
            "completed": len(successful),
            "completion_rate": len(successful) / len(rows),
            "median_seconds_successful": statistics.median(durations) if durations else None,
            "median_hints": statistics.median(row.get("hints", 0) for row in rows),
        }
    result["limitations"] = [
        "只统计实际录入的真实记录，不生成参与者。",
        "小样本探索测试不能外推为所有商家效果。",
        "耗时不等于收益，完成率不等于留存。",
    ]
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--path", type=Path, default=DEFAULT_PATH)
    subparsers = parser.add_subparsers(dest="command", required=True)
    add = subparsers.add_parser("add")
    add.add_argument("--participant", required=True, help="P01等匿名编号")
    add.add_argument("--role", choices=sorted(ROLES), required=True)
    add.add_argument("--task", choices=sorted(TASKS), required=True)
    add.add_argument("--completed", choices=["yes", "no"], required=True)
    add.add_argument("--seconds", type=float, required=True)
    add.add_argument("--hints", type=int, default=0)
    add.add_argument("--issue", default="")
    add.add_argument("--quote", default="")
    add.add_argument("--quote-consent", choices=["yes", "no"], default="no")
    summary = subparsers.add_parser("summary")
    summary.add_argument("--output", type=Path)
    args = parser.parse_args()

    records = load_records(args.path)
    if args.command == "add":
        participant = clean_text(args.participant, 20).upper()
        if not re.fullmatch(r"P\d{2,4}", participant):
            raise ValueError("参与者编号必须是P01、P02等匿名格式")
        if args.seconds < 0 or args.hints < 0:
            raise ValueError("耗时和提示次数不能为负")
        issue = clean_text(args.issue)
        quote = clean_text(args.quote)
        if quote and args.quote_consent != "yes":
            raise ValueError("引用原话必须取得明确同意")
        record = {
            "record_id": uuid.uuid4().hex,
            "participant_id": participant,
            "role": args.role,
            "recorded_at": datetime.now(timezone.utc).isoformat(),
            "tasks": [{
                "task": args.task,
                "completed": args.completed == "yes",
                "duration_seconds": args.seconds,
                "hints": args.hints,
                "issue": issue,
            }],
            "quote": quote,
            "quote_consent": args.quote_consent == "yes",
            "is_real_session": True,
        }
        records.append(record)
        args.path.parent.mkdir(parents=True, exist_ok=True)
        args.path.write_text(json.dumps(records, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"saved": record["record_id"], "participant": participant, "task": args.task}, ensure_ascii=False))
    else:
        result = summarize(records)
        text = json.dumps(result, ensure_ascii=False, indent=2)
        if args.output:
            args.output.write_text(text + "\n", encoding="utf-8")
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
