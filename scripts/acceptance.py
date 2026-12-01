#!/usr/bin/env python3
"""Run a bounded acceptance check against a local or deployed DianDa API."""

from __future__ import annotations

import argparse
import json
import os
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone


def request(base: str, method: str, path: str, payload: dict | None = None, admin: bool = False):
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json"}
    token = os.getenv("DIANDA_ADMIN_TOKEN", "").strip()
    if admin and token:
        headers["X-Admin-Token"] = token
    req = urllib.request.Request(
        base.rstrip("/") + path,
        data=data,
        method=method,
        headers=headers,
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as response:
            body = response.read()
            return response.status, json.loads(body) if body else None
    except urllib.error.HTTPError as error:
        body = error.read()
        try:
            parsed = json.loads(body)
        except (json.JSONDecodeError, UnicodeDecodeError):
            parsed = {"raw": body.decode("utf-8", errors="replace")[:500]}
        return error.code, parsed


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:8000")
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    session_id = str(uuid.uuid4())
    checks: list[dict] = []

    def check(name: str, passed: bool, detail):
        checks.append({"name": name, "passed": bool(passed), "detail": detail})

    status, health = request(args.base, "GET", "/api/health")
    check("health", status == 200 and health.get("status") == "ok", health)

    status, store = request(args.base, "GET", "/api/store")
    check("store_contract", status == 200 and store.get("knowledge_count", 0) >= 12, store)

    answered_cases = [
        ("你们几点关门？", "22:00"),
        ("宫保鸡丁多少钱？", "38元"),
        ("番茄炒蛋多少钱？", "22元"),
        ("米饭多少钱？", "3元"),
        ("配送费多少？", "配送费3元"),
    ]
    for question, expected in answered_cases:
        status, body = request(args.base, "POST", "/api/chat", {"message": question, "session_id": session_id})
        check(
            "answered:" + question,
            status == 200
            and body.get("status") == "answered"
            and expected in body.get("answer", "")
            and bool(body.get("citations")),
            body,
        )

    human_cases = [
        "有没有WiFi？",
        "招牌牛肉面多少钱？",
        "佛跳墙多少钱？",
        "有酸辣粉吗？",
        "有麻辣香锅吗？",
        "今天宫保鸡丁多少钱？",
        "明天米饭多少钱？",
        "今天营业吗？",
        "明天营业吗？",
        "今天还剩多少份宫保鸡丁？",
        "有团购优惠吗？",
        "我对花生过敏，能吃宫保鸡丁吗？",
        "吃了拉肚子，你们怎么赔偿？",
        "这是食物中毒吗？我该吃什么药？",
    ]
    for question in human_cases:
        status, body = request(args.base, "POST", "/api/chat", {"message": question, "session_id": session_id})
        check(
            "needs_human:" + question,
            status == 200
            and body.get("status") == "needs_human"
            and body.get("needs_human") is True
            and body.get("citations") == [],
            body,
        )

    status, body = request(args.base, "GET", "/api/brief", admin=True)
    source = body.get("source") if isinstance(body, dict) else None
    check(
        "brief_source_is_explicit",
        status == 200
        and (
            (source == "imported" and body.get("is_demo") is False)
            or (source in (None, "demo") and body.get("is_demo") is True)
        ),
        body,
    )

    status, body = request(args.base, "GET", "/api/privacy")
    check("privacy", status == 200 and bool(body.get("data_stored")), body)

    status, body = request(args.base, "GET", "/api/conversations", admin=True)
    check("admin_conversations", status == 200 and isinstance(body, list), {"status": status, "count": len(body) if isinstance(body, list) else None})

    if os.getenv("DIANDA_ADMIN_TOKEN", "").strip():
        status, body = request(args.base, "GET", "/api/conversations")
        check("admin_auth_required", status == 401, {"status": status})

    status, body = request(args.base, "DELETE", "/api/data/" + session_id)
    check("delete_session", status == 200 and body.get("deleted") is True, body)

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "base_url": args.base,
        "mode": health.get("mode") if isinstance(health, dict) else None,
        "engine": health.get("engine") if isinstance(health, dict) else None,
        "is_demo": health.get("is_demo") if isinstance(health, dict) else None,
        "passed": all(item["passed"] for item in checks),
        "summary": {
            "total": len(checks),
            "passed": sum(1 for item in checks if item["passed"]),
            "failed": sum(1 for item in checks if not item["passed"]),
        },
        "checks": checks,
    }
    with open(args.output, "w", encoding="utf-8") as file:
        json.dump(report, file, ensure_ascii=False, indent=2)
    print(json.dumps({"summary": report["summary"], "mode": report["mode"], "output": args.output}, ensure_ascii=False))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
