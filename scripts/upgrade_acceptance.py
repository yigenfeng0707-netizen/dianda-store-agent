#!/usr/bin/env python3
"""Acceptance checks for DianDa V2 ecosystem and data capabilities."""

from __future__ import annotations

import argparse
import csv
import http.client
import io
import json
import os
import subprocess
import tempfile
import urllib.parse
import uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def request(base: str, method: str, path: str, payload=None, *, raw: bytes | None = None, content_type: str | None = None, admin: bool = False):
    headers = {}
    data = raw
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        content_type = "application/json"
    if content_type:
        headers["Content-Type"] = content_type
    token = os.getenv("DIANDA_ADMIN_TOKEN", "").strip()
    if admin and token:
        headers["X-Admin-Token"] = token
    parsed = urllib.parse.urlsplit(base.rstrip("/") + path)
    if parsed.scheme != "http" or not parsed.hostname:
        raise ValueError("验收脚本目前仅支持本地HTTP地址")
    connection = http.client.HTTPConnection(parsed.hostname, parsed.port or 80, timeout=15)
    target = parsed.path + (("?" + parsed.query) if parsed.query else "")
    try:
        connection.request(method, target, body=data, headers=headers)
        response = connection.getresponse()
        body = response.read()
        if not body:
            return response.status, None
        if "json" in response.getheader("Content-Type", ""):
            return response.status, json.loads(body)
        return response.status, body.decode("utf-8", errors="replace")
    finally:
        connection.close()


def multipart(field: str, filename: str, data: bytes, file_type: str = "text/csv") -> tuple[bytes, str]:
    boundary = "----dianda-" + uuid.uuid4().hex
    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="{field}"; filename="{filename}"\r\n'
        f"Content-Type: {file_type}\r\n\r\n"
    ).encode("utf-8") + data + f"\r\n--{boundary}--\r\n".encode("utf-8")
    return body, f"multipart/form-data; boundary={boundary}"


def upload_csv(base: str, filename: str, data: bytes) -> tuple[int, object]:
    """Use curl for multipart to avoid urllib/http.client transfer differences."""
    token = os.getenv("DIANDA_ADMIN_TOKEN", "").strip()
    with tempfile.NamedTemporaryFile(suffix=".csv", delete=False) as file:
        file.write(data)
        path = file.name
    try:
        command = [
            "curl", "--silent", "--show-error", "--write-out", "\n%{http_code}",
            "-X", "POST", f"{base.rstrip('/')}/api/business/import?store_id=store-demo",
            "-H", f"X-Admin-Token: {token}", "-F", f"file=@{path};filename={filename};type=text/csv",
        ]
        result = subprocess.run(command, capture_output=True, text=True, check=False, timeout=30)
        if result.returncode != 0:
            raise RuntimeError(result.stderr.strip())
        body, status = result.stdout.rsplit("\n", 1)
        try:
            parsed = json.loads(body)
        except json.JSONDecodeError:
            parsed = {"raw": body[:500]}
        return int(status), parsed
    finally:
        Path(path).unlink(missing_ok=True)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:8000")
    parser.add_argument("--output", type=Path, default=ROOT / "submission" / "upgrade-acceptance.json")
    args = parser.parse_args()
    checks: list[dict] = []

    def check(name: str, passed: bool, detail=None):
        checks.append({"name": name, "passed": bool(passed), "detail": detail})

    status, stores = request(args.base, "GET", "/api/stores")
    store_ids = [item.get("id") for item in stores] if isinstance(stores, list) else []
    check("store_list", status == 200 and "store-demo" in store_ids and len(store_ids) >= 2, stores)
    other_store = next((item for item in store_ids if item != "store-demo"), None)

    if other_store:
        status_a, a = request(args.base, "GET", "/api/store?store_id=store-demo")
        status_b, b = request(args.base, "GET", f"/api/store?store_id={other_store}")
        check("store_context", status_a == status_b == 200 and a.get("name") != b.get("name"), {"a": a, "b": b})
        status, knowledge = request(args.base, "GET", f"/api/knowledge?store_id={other_store}&status=published")
        check("store_knowledge_isolation", status == 200 and bool(knowledge), {"count": len(knowledge) if isinstance(knowledge, list) else None})

    status, capabilities = request(args.base, "GET", "/api/agent/capabilities")
    check("agent_capabilities", status == 200 and bool(capabilities), capabilities)

    session_id = str(uuid.uuid4())
    status, answer = request(args.base, "POST", "/api/agent/ask", {
        "store_id": "store-demo", "question": "你们几点关门？", "session_id": session_id,
    })
    check("agent_grounded_answer", status == 200 and answer.get("status") == "answered" and bool(answer.get("citations")), answer)
    status, unknown = request(args.base, "POST", "/api/agent/ask", {
        "store_id": "store-demo", "question": "佛跳墙多少钱？", "session_id": session_id,
    })
    check("agent_unknown_to_human", status == 200 and unknown.get("status") == "needs_human" and unknown.get("citations") == [], unknown)
    request(args.base, "DELETE", f"/api/data/{session_id}")

    status, template = request(args.base, "GET", "/api/business/template", admin=True)
    check("business_template", status == 200 and (isinstance(template, str) or bool(template)), template)

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["date", "orders", "revenue", "item", "rating", "review"])
    run_id = uuid.uuid4().hex[:8]
    writer.writerow(["2026-12-01", "2", "76.00", f"验收鸡丁{run_id}", "5", "测试导入"])
    writer.writerow(["2026-12-01", "1", "22.00", f"验收番茄{run_id}", "4", "测试导入"])
    raw = buffer.getvalue().encode("utf-8")
    status, imported = upload_csv(args.base, "acceptance.csv", raw)
    check("business_import", status == 200 and imported.get("imported_rows", 0) >= 2, imported)

    bad = "date,orders,revenue,item,rating,review\n2026-12-01,not-a-number,76.00,宫保鸡丁,5,测试\n".encode("utf-8")
    status, invalid = upload_csv(args.base, "invalid.csv", bad)
    check("business_import_validation", status in (400, 422) and bool(invalid), invalid)

    status, insights = request(args.base, "GET", "/api/business/insights?store_id=store-demo&question=" + urllib.parse.quote("昨天卖得怎样？"), admin=True)
    check("business_insights", status == 200 and bool(insights), insights)

    status, health = request(args.base, "GET", "/api/knowledge/health?store_id=store-demo", admin=True)
    check("knowledge_health", status == 200 and isinstance(health, dict), health)

    status, estimate = request(args.base, "POST", "/api/impact/estimate", {
        "period_days": 7, "daily_questions": 30, "seconds_per_question": 45, "automation_rate": 0.6,
    }, admin=True)
    check("impact_estimate", status == 200 and estimate.get("is_estimate", True) and bool(estimate.get("formula")), estimate)

    if os.getenv("DIANDA_ADMIN_TOKEN", "").strip():
        status, _ = request(args.base, "GET", "/api/business/insights?store_id=store-demo&question=test")
        check("v2_admin_auth", status == 401, {"status": status})

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "base_url": args.base,
        "passed": all(item["passed"] for item in checks),
        "summary": {
            "total": len(checks),
            "passed": sum(item["passed"] for item in checks),
            "failed": sum(not item["passed"] for item in checks),
        },
        "checks": checks,
        "limitations": ["本报告为技术验收，不是商家效果或真实用户研究。"],
    }
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"passed": report["passed"], "summary": report["summary"], "output": str(args.output)}, ensure_ascii=False))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
