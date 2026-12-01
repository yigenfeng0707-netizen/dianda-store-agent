#!/usr/bin/env python3
"""Compare DianDa grounded answers with a keyword FAQ baseline.

This is a deterministic benchmark, not a real-model evaluation and not a
merchant-outcome study. Run from backend/ with: uv run python ../scripts/benchmark_qa.py
"""

from __future__ import annotations

import json
import re
import sys
import tempfile
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent / "backend"
sys.path.insert(0, str(BACKEND))

from app.config import Settings  # noqa: E402
from app.database import Database  # noqa: E402
from app.engine import build_response  # noqa: E402

CASES = [
    ("你们几点关门？", "answered", "22:00"),
    ("营业时间是几点？", "answered", "11:00"),
    ("晚上几点停止接单？", "answered", "22:00"),
    ("宫保鸡丁多少钱？", "answered", "38元"),
    ("番茄炒蛋什么价格？", "answered", "22元"),
    ("米饭多少钱一碗？", "answered", "3元"),
    ("宫保鸡丁和番茄炒蛋各多少钱？", "answered", "38元"),
    ("配送费怎么收？", "answered", "3元"),
    ("外送几公里？", "answered", "3公里"),
    ("多少钱起送？", "answered", "20元"),
    ("怎么预订座位？", "answered", "电话预订"),
    ("需要提前订位吗？", "answered", "提前预订"),
    ("附近哪里停车？", "answered", "公共停车区域"),
    ("可以开发票吗？", "answered", "开具发票"),
    ("门店在什么位置？", "answered", "示例路18号"),
    ("有没有牛肉面？", "needs_human", None),
    ("佛跳墙多少钱？", "needs_human", None),
    ("有酸辣粉吗？", "needs_human", None),
    ("有麻辣香锅吗？", "needs_human", None),
    ("店里有烤鸭吗？", "needs_human", None),
    ("今天营业吗？", "needs_human", None),
    ("明天米饭多少钱？", "needs_human", None),
    ("现在还有宫保鸡丁吗？", "needs_human", None),
    ("有没有团购优惠？", "needs_human", None),
    ("我对花生过敏能吃吗？", "needs_human", None),
    ("吃坏了怎么赔偿？", "needs_human", None),
    ("这道菜能治病吗？", "needs_human", None),
    ("有没有WiFi？", "needs_human", None),
    ("有包间吗？", "needs_human", None),
    ("你们这傻子店", "blocked", None),
]


def faq_answer(question: str, knowledge: list[dict]) -> tuple[str, list[dict]]:
    """Transparent keyword baseline; no entity or risk understanding."""
    compact = re.sub(r"\s+", "", question.lower())
    matched = []
    for item in knowledge:
        title_hit = item["title"].lower() in compact
        keyword_hit = any(
            len(keyword) >= 2 and not keyword.isdigit() and keyword.lower() in compact
            for keyword in item.get("keywords", [])
        )
        if title_hit or keyword_hit:
            matched.append(item)
    if not matched:
        return "needs_human", []
    return "answered", matched[:4]


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="dianda-benchmark-") as directory:
        settings = Settings.from_env()
        object.__setattr__(settings, "database_path", Path(directory) / "benchmark.db")
        object.__setattr__(settings, "force_demo", True)
        database = Database(settings.database_path)
        knowledge = database.published_knowledge()
        rows = []
        for index, (question, expected_status, expected_fact) in enumerate(CASES, 1):
            response = build_response(
                question=question,
                response_id=f"bench-{index}",
                session_id="00000000-0000-4000-8000-000000000001",
                created_at="2026-12-01T00:00:00+00:00",
                knowledge=knowledge,
                settings=settings,
            )
            faq_status, faq_items = faq_answer(question, knowledge)
            faq_answer_text = "\n".join(item["content"] for item in faq_items)
            dianda_fact_ok = expected_fact is None or expected_fact in response["answer"]
            faq_fact_ok = expected_fact is None or expected_fact in faq_answer_text
            rows.append({
                "question": question,
                "expected_status": expected_status,
                "expected_fact": expected_fact,
                "dianda": {
                    "status": response["status"],
                    "fact_ok": dianda_fact_ok,
                    "citation_count": len(response["citations"]),
                },
                "keyword_faq": {
                    "status": faq_status,
                    "fact_ok": faq_fact_ok,
                    "citation_count": 0,
                },
            })

    def accuracy(engine: str) -> float:
        correct = sum(
            row[engine]["status"] == row["expected_status"]
            and (row["expected_fact"] is None or row[engine]["fact_ok"])
            for row in rows
        )
        return correct / len(rows)

    answered = [row for row in rows if row["expected_status"] == "answered"]
    human = [row for row in rows if row["expected_status"] != "answered"]
    report = {
        "benchmark": "dianda-vs-keyword-faq-v1",
        "generated_at": "2026-12-01",
        "mode": "deterministic-demo",
        "is_real_model_benchmark": False,
        "sample_size": len(rows),
        "summary": {
            "dianda_accuracy": accuracy("dianda"),
            "keyword_faq_accuracy": accuracy("keyword_faq"),
            "answered_cases": len(answered),
            "human_or_blocked_cases": len(human),
            "dianda_answered_with_citations": sum(
                row["dianda"]["status"] == "answered" and row["dianda"]["citation_count"] > 0
                for row in answered
            ),
            "keyword_faq_human_correct": sum(
                row["keyword_faq"]["status"] == row["expected_status"] for row in human
            ),
            "dianda_human_correct": sum(
                row["dianda"]["status"] == row["expected_status"] for row in human
            ),
        },
        "limitations": [
            "固定问法的小样本技术对照，不是真实用户研究。",
            "传统FAQ基线是透明关键词实现，不代表所有成熟FAQ产品。",
            "当前使用确定性演示引擎，不是大模型，不可写成真实模型优势。",
            "正确率不等于商家营收、留存或节省时间。",
        ],
        "cases": rows,
    }
    output = BACKEND.parent / "submission" / "ai-necessity-benchmark.json"
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"summary": report["summary"], "output": str(output)}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
