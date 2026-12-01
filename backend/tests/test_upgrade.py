from __future__ import annotations

import csv
import io
import json
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient


def chat(client, store_id="store-demo", message="几点关门？"):
    return client.post("/api/chat", json={"store_id": store_id, "message": message, "session_id": str(uuid.uuid4())})


def knowledge(client, store_id="store-demo", **overrides):
    payload = {"store_id": store_id, "title": "测试知识", "content": "测试内容。", "category": "service", "keywords": ["测试"]}
    payload.update(overrides)
    return client.post("/api/knowledge", params={"store_id": store_id}, json={k: v for k, v in payload.items() if k != "store_id"})


def business_csv(rows):
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(["date", "orders", "revenue", "item", "rating", "review"])
    writer.writerows(rows)
    return output.getvalue().encode("utf-8")


def upload(client, data, store_id="store-demo", headers=None):
    return client.post(f"/api/business/import?store_id={store_id}", files={"file": ("business.csv", data, "text/csv")}, headers=headers or {})


def test_stores_are_demo_and_distinct(client):
    stores = client.get("/api/stores").json()
    assert [row["id"] for row in stores] == ["store-demo", "store-b"]
    assert all(row["is_demo"] is True and "演示" in row["description"] for row in stores)
    default = client.get("/api/store").json()
    explicit = client.get("/api/store", params={"store_id": "store-demo"}).json()
    assert default == explicit
    assert client.get("/api/store").json()["id"] == "store-demo"
    assert client.get("/api/store", params={"store_id": "missing"}).status_code == 404
    assert client.get("/api/store", params={"store_id": "../bad"}).status_code == 422


def test_knowledge_and_grounded_answers_are_store_isolated(client):
    demo = chat(client).json()
    second = chat(client, "store-b").json()
    assert "22:00" in demo["answer"] and "21:30" not in demo["answer"]
    assert "21:30" in second["answer"] and "22:00" not in second["answer"]
    assert demo["store_id"] == "store-demo" and second["store_id"] == "store-b"
    assert demo["citations"][0]["id"] != second["citations"][0]["id"]
    assert chat(client, "store-demo", "桂花拿铁多少钱？").json()["status"] == "needs_human"
    assert "28元" in chat(client, "store-b", "桂花拿铁多少钱？").json()["answer"]
    assert "38元" in chat(client, "store-demo", "宫保鸡丁多少钱？").json()["answer"]
    assert chat(client, "store-b", "宫保鸡丁多少钱？").json()["status"] == "needs_human"
    demo_items = client.get("/api/knowledge", params={"store_id": "store-demo"}).json()
    second_items = client.get("/api/knowledge", params={"store_id": "store-b"}).json()
    assert {row["id"] for row in demo_items}.isdisjoint(row["id"] for row in second_items)
    assert chat(client, "missing").status_code == 404
    assert chat(client, "store-demo", "x", ).json()["store_id"] == "store-demo"


def test_same_session_id_is_scoped_by_store_for_read_correct_delete(client):
    session_id = str(uuid.uuid4())
    demo = client.post("/api/chat", json={"store_id": "store-demo", "session_id": session_id, "message": "几点关门？"}).json()
    second = client.post("/api/chat", json={"store_id": "store-b", "session_id": session_id, "message": "几点关门？"}).json()
    assert demo["id"] != second["id"]
    assert [row["id"] for row in client.get("/api/conversations").json()] == [demo["id"]]
    assert [row["id"] for row in client.get("/api/conversations", params={"store_id": "store-b"}).json()] == [second["id"]]
    assert client.get(f"/api/conversations/{second['id']}").status_code == 404
    assert client.get(f"/api/conversations/{demo['id']}", params={"store_id": "store-b"}).status_code == 404
    correction = client.post(f"/api/conversations/{demo['id']}/correction", json={"corrected_answer": "门店测试补充。"}).json()
    assert correction["store_id"] == "store-demo"
    assert client.get("/api/corrections", params={"store_id": "store-b"}).json() == []
    assert client.post(f"/api/conversations/{second['id']}/correction", params={"store_id": "store-demo"}, json={"corrected_answer": "串店内容"}).status_code == 404
    assert client.post(f"/api/corrections/{correction['id']}/approve", params={"store_id": "store-b"}).status_code == 404
    client.delete(f"/api/data/{session_id}", params={"store_id": "store-b"})
    assert len(client.get("/api/conversations", params={"store_id": "store-b"}).json()) == 0
    assert len(client.get("/api/conversations").json()) == 1
    client.delete(f"/api/data/{session_id}")
    assert client.get("/api/conversations").json() == []
    assert client.get("/api/corrections").json() == []


def test_stats_publish_and_export_are_store_isolated(client):
    assert client.get("/api/stats").json()["total_questions"] == 0
    assert client.get("/api/stats", params={"store_id": "store-b"}).json()["total_questions"] == 0
    chat(client, "store-b")
    assert client.get("/api/stats").json()["total_questions"] == 0
    assert client.get("/api/stats", params={"store_id": "store-b"}).json()["total_questions"] == 1
    created = knowledge(client, "store-b", title="仅B服务", content="B店专属服务。").json()
    assert all(row["id"] != created["id"] for row in client.get("/api/knowledge", params={"store_id": "store-demo"}).json())
    assert client.patch(f"/api/knowledge/{created['id']}", json={"content": "不应修改"}).status_code == 404
    client.post("/api/knowledge/publish", params={"store_id": "store-b"})
    assert client.get("/api/store").json()["published_version"] == 1
    assert client.get("/api/store", params={"store_id": "store-b"}).json()["published_version"] == 2
    exported = client.get("/api/knowledge/export", params={"store_id": "store-b"}).json()
    assert exported["store"]["id"] == "store-b"
    assert created["id"] in {row["id"] for row in exported["published"]}


def test_agent_capabilities_public_and_ask_matches_grounded_engine(client):
    capabilities = client.get("/api/agent/capabilities")
    assert capabilities.status_code == 200
    body = capabilities.json()
    assert body["protocol"] == "http-json"
    assert "POST /api/agent/ask" in body["endpoints"]
    raw = capabilities.text
    assert "admin_token" not in raw and "OPENAI_API_KEY" not in raw and "password" not in raw
    answer = client.post("/api/agent/ask", json={"store_id": "store-b", "question": "几点关门？"}).json()
    direct = chat(client, "store-b").json()
    assert answer["store_id"] == "store-b" and answer["status"] == "answered"
    assert answer["answer"] == direct["answer"]
    assert answer["citations"][0]["id"] == direct["citations"][0]["id"]
    assert answer["session_id"]
    assert client.post("/api/agent/ask", json={"store_id": "store-b", "question": "x", "session_id": "demo-session"}).status_code == 422
    assert client.post("/api/agent/ask", json={"store_id": "unknown", "question": "几点关门？"}).status_code == 404


def test_agent_public_ask_and_write_auth_on_same_admin_token(client_factory):
    token = "upgrade-secret"
    with TestClient(client_factory(admin_token=token)) as client:
        headers = {"X-Admin-Token": token}
        assert client.get("/api/agent/capabilities").status_code == 200
        public = client.post("/api/agent/ask", json={"store_id": "store-b", "question": "几点关门？", "session_id": str(uuid.uuid4())})
        assert public.status_code == 200
        assert client.post("/api/knowledge", params={"store_id": "store-b"}, json={"title": "写", "content": "写"}).status_code == 401
        assert client.post("/api/knowledge", params={"store_id": "store-b"}, json={"title": "写", "content": "写"}, headers={"X-Admin-Token": "wrong"}).status_code == 401
        assert client.post("/api/knowledge", params={"store_id": "store-b"}, json={"title": "写", "content": "写"}, headers=headers).status_code == 201
        assert client.post("/api/business/import?store_id=store-b").status_code == 401
        assert client.get("/api/business/insights", params={"store_id": "store-b"}).status_code == 401
        assert client.get("/api/brief", params={"store_id": "store-b"}).status_code == 401
        assert client.get("/api/conversations", params={"store_id": "store-b"}).status_code == 401
        assert client.get("/api/conversations", params={"store_id": "store-b"}, headers=headers).json()[0]["store_id"] == "store-b"
        assert client.get("/api/brief", params={"store_id": "store-demo"}, headers=headers).json()["metrics"]["total_questions"] == 0


def test_business_template_and_import_brief_and_reviews(client):
    template = client.get("/api/business/template")
    assert template.status_code == 200
    assert "text/csv" in template.headers["content-type"]
    assert "attachment" in template.headers["content-disposition"]
    assert template.content.splitlines()[0] == b"date,orders,revenue,item,rating,review"
    rows = business_csv([
        ["2026-11-30", 10, "380.00", "宫保鸡丁", 4.5, "口味稳定"],
        ["2026-11-30", 5, "110.00", "米饭", 4, "很好"],
        ["2026-12-01", 12, "456.00", "宫保鸡丁", 4.8, "分量足"],
    ])
    result = upload(client, rows).json()
    assert result["imported_rows"] == 3 and result["source"] == "imported"
    brief = client.get("/api/brief").json()
    assert brief["source"] == "imported" and brief["is_demo"] is False
    assert "导入" in brief["data_source"]
    assert brief["metrics"]["record_count"] == 3
    assert brief["metrics"]["orders"] == 27
    assert brief["metrics"]["revenue"] == 946.0
    assert brief["period"] == "2026-11-30 至 2026-12-01（导入记录）"
    assert client.get("/api/brief", params={"store_id": "store-b"}).json()["source"] == "demo"
    with client.app.state.db.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM business_metrics WHERE store_id='store-demo'").fetchone()[0] == 3
        assert conn.execute("SELECT COUNT(*) FROM reviews WHERE store_id='store-demo'").fetchone()[0] == 3
        assert conn.execute("SELECT COUNT(*) FROM reviews WHERE store_id='store-b'").fetchone()[0] == 0


@pytest.mark.parametrize("rows,expected_field", [
    ([["2026-02-30", 1, "10", "菜", 4, ""]], "date"),
    ([["2026-12-01", -1, "10", "菜", 4, ""]], "orders"),
    ([["2026-12-01", 1.5, "10", "菜", 4, ""]], "orders"),
    ([["2026-12-01", 1, "-10", "菜", 4, ""]], "revenue"),
    ([["2026-12-01", 1, "10.001", "菜", 4, ""]], "revenue"),
    ([["2026-12-01", 1, "10", "", 4, ""]], "item"),
    ([["2026-12-01", 1, "10", "菜", 6, ""]], "rating"),
    ([["2026-12-01", 1, "10", "菜", 4, "x" * 2001]], "review"),
])
def test_csv_invalid_rows_report_errors_and_write_nothing(client, rows, expected_field):
    valid = business_csv([["2026-11-30", 1, "10", "有效菜", 4, "有效"]])
    invalid = business_csv(rows)
    data = valid + invalid.split(b"\r\n", 1)[1]
    response = upload(client, data)
    assert response.status_code == 422
    body = response.json()["detail"]
    assert body["message"] == "CSV 校验失败，未写入任何记录"
    assert body["errors"][0]["row"] == 3
    assert body["errors"][0]["field"] == expected_field
    with client.app.state.db.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM business_metrics").fetchone()[0] == 0
    assert client.get("/api/brief").json()["source"] == "demo"


def test_csv_bad_header_encoding_malformed_and_empty(client):
    for data, field in [
        (b"date,orders\n2026-01-01,1\n", "header"),
        (b"", "file"),
        (b"date,orders,revenue,item,rating,review\n\xff,1,1,x,4,y", "file"),
        (b"date,orders,revenue,item,rating,review\n2026-01-01,1,1,x,4,\"unterminated", "file"),
        (b"date,orders,revenue,item,rating,review\n2026-01-01,1,1,x,4,y,extra", "row"),
        (b"date,orders,revenue,item,rating,date\n2026-01-01,1,1,x,4,y,2026-01-01", "header"),
    ]:
        response = upload(client, data)
        assert response.status_code == 422, data
        assert response.json()["detail"]["errors"][0]["field"] == field


def test_csv_upsert_and_store_isolation(client):
    first = business_csv([["2026-12-01", 5, "100", "宫保鸡丁", 4, "第一次"]])
    second = business_csv([["2026-12-01", 7, "140", "宫保鸡丁", 5, "更新"]])
    upload(client, first)
    upload(client, second)
    assert client.get("/api/brief").json()["metrics"]["orders"] == 7
    assert client.get("/api/brief").json()["metrics"]["record_count"] == 1
    insights = client.get("/api/business/insights", params={"question": "昨天卖得怎样"}).json()
    assert len([ref for ref in insights["references"] if ref["type"] == "review"]) == 1
    upload(client, business_csv([["2026-12-01", 100, "9999", "咖啡", 5, ""]]), "store-b")
    assert client.get("/api/brief").json()["metrics"]["orders"] == 7
    assert client.get("/api/brief", params={"store_id": "store-b"}).json()["metrics"]["orders"] == 100


def test_business_insights_only_uses_imported_records_and_explains_basis(client):
    empty = client.get("/api/business/insights", params={"store_id": "store-b", "question": "昨天卖得怎样"}).json()
    assert empty["status"] == "no_data" and empty["needs_human"] is True
    assert "导入" in empty["answer"] and empty["references"] == []
    chat(client, "store-b")
    assert client.get("/api/business/insights", params={"store_id": "store-b"}).json()["status"] == "no_data"
    upload(client, business_csv([
        ["2026-11-29", 10, "300", "宫保鸡丁", 3, "偏慢"],
        ["2026-11-30", 12, "480", "宫保鸡丁", 4.5, "满意"],
        ["2026-11-30", 5, "100", "米饭", "", ""],
    ]))
    answer = client.get("/api/business/insights", params={"question": "昨天卖得怎样？哪些菜该关注？"}).json()
    assert answer["status"] == "answered" and answer["source"] == "imported"
    assert answer["metrics"] == {"record_count": 3, "orders": 27, "revenue": 880.0}
    assert "580.00" in answer["answer"] and "+280.00" in answer["answer"]
    assert answer["selected_date"] == "2026-11-30"
    assert answer["top_items"][0]["item"] == "宫保鸡丁"
    assert answer["references"] and all(ref["store_id"] == "store-demo" for ref in answer["references"])
    assert any("去重" in definition for definition in answer["statistical_definitions"])
    assert "不是收益保证" in answer["answer"]


def test_expired_knowledge_not_answered_and_health_counts(client):
    past = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
    future = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
    expired = knowledge(client, title="过期菜单", content="过期菜品售价99元。", category="menu", keywords=["过期菜品"], expires_at=past).json()
    active = knowledge(client, title="有效菜单", content="有效菜品售价55元。", category="menu", keywords=["有效菜品"], expires_at=future).json()
    missing = knowledge(client, title="缺失关键词", content="该条知识缺少关键词。", category="hours", keywords=[]).json()
    health = client.get("/api/knowledge/health").json()
    assert health["expired_count"] == 1 and health["expired"][0]["id"] == expired["id"]
    assert health["missing_metadata_count"] == 1 and health["missing_metadata"][0]["id"] == missing["id"]
    assert health["conflict_count"] == 0
    client.post("/api/knowledge/publish")
    assert chat(client, message="过期菜品多少钱？").json()["status"] == "needs_human"
    assert "99元" not in chat(client, message="过期菜品多少钱？").json()["answer"]
    assert "55元" in chat(client, message="有效菜品多少钱？").json()["answer"]
    assert active["id"] in {row["id"] for row in client.get("/api/knowledge", params={"status": "published"}).json()}
    assert client.get("/api/knowledge/health", params={"store_id": "store-b"}).json()["expired_count"] == 0


def test_conflict_blocks_publish_and_answer_and_health_reports_it(client):
    published = client.get("/api/knowledge", params={"status": "published"}).json()
    published_id = next(row["id"] for row in published if row["title"] == "营业时间")
    original = client.patch(f"/api/knowledge/{published_id}", json={"conflict_key": "shared-hours", "expires_at": "2999-01-01T00:00:00+00:00"}).json()
    # 先把带冲突键的修订发布，再引入不同内容的草稿，线上冲突才影响自动回答。
    assert client.post("/api/knowledge/publish").status_code == 200
    conflicting = knowledge(client, title="冲突时间", content="营业时间为10:00至19:00。", category="hours", keywords=["冲突营业"], conflict_key="shared-hours").json()
    health = client.get("/api/knowledge/health").json()
    assert health["conflict_count"] == 1
    assert set(health["conflicts"][0]["knowledge_ids"]) == {original["id"], conflicting["id"]}
    blocked = client.post("/api/knowledge/publish")
    assert blocked.status_code == 409
    assert "冲突" in blocked.json()["detail"] and "shared-hours" in blocked.json()["detail"]
    assert chat(client, message="你们几点关门？").json()["status"] == "needs_human"
    # 修改草稿为相同内容后解除冲突；同内容不视为冲突。
    client.patch(f"/api/knowledge/{conflicting['id']}", json={"content": original["content"]})
    assert client.get("/api/knowledge/health").json()["conflict_count"] == 0
    published = client.post("/api/knowledge/publish")
    assert published.status_code == 200
    assert chat(client, message="你们几点关门？").json()["status"] == "answered"


def test_conflicting_published_knowledge_is_excluded_from_grounding(client):
    published = client.get("/api/knowledge", params={"status": "published"}).json()
    hours = next(row for row in published if row["title"] == "营业时间")
    client.patch(f"/api/knowledge/{hours['id']}", json={"conflict_key": "hours-key", "expires_at": "2999-01-01T00:00:00+00:00"})
    assert client.post("/api/knowledge/publish").status_code == 200
    conflicting = knowledge(client, title="另一套营业时间", content="每日01:00至02:00营业。", category="hours", keywords=["关门"], conflict_key="hours-key").json()
    response = chat(client).json()
    assert response["status"] == "needs_human" and response["citations"] == []
    # 同一冲突 key 在另一门店互不影响。
    assert chat(client, "store-b").json()["status"] == "answered"
    assert client.get("/api/knowledge/health", params={"store_id": "store-b"}).json()["conflict_count"] == 0


@pytest.mark.parametrize("expiry", ["not-a-date", "2026-12-31T23:59:59"])
def test_knowledge_expiry_requires_timezone(client, expiry):
    assert knowledge(client, expires_at=expiry).status_code == 422
    assert client.patch(f"/api/knowledge/{client.get('/api/knowledge').json()[0]['id']}", json={"expires_at": expiry}).status_code == 422


def test_impact_estimate_formula_assumptions_and_validation(client):
    response = client.post("/api/impact/estimate", json={"period_days": 30, "daily_questions": 20, "seconds_per_question": 90, "automation_rate": 0.5})
    assert response.status_code == 200
    body = response.json()
    assert body["total_questions"] == 600
    assert body["automated_questions"] == 300
    assert body["estimated_hours_saved"] == 7.5
    assert body["estimated_workdays_saved"] == 0.9375
    assert "period_days" in body["formula"] and "3600" in body["formula"]
    assert body["assumptions"] and "estimate not guarantee" in body["notice"]
    zero = client.post("/api/impact/estimate", json={"period_days": 1, "daily_questions": 1, "seconds_per_question": 1, "automation_rate": 0}).json()
    assert zero["estimated_hours_saved"] == 0
    for field, value in [("period_days", 0), ("daily_questions", 0), ("seconds_per_question", -1), ("automation_rate", 1.1)]:
        payload = {"period_days": 1, "daily_questions": 1, "seconds_per_question": 1, "automation_rate": 0.5, field: value}
        assert client.post("/api/impact/estimate", json=payload).status_code == 422


def test_insults_including_son_are_blocked(client):
    for message in ["你们这傻子店", "傻比", "傻逼"]:
        response = chat(client, message=message).json()
        assert response["status"] == "blocked" and response["needs_human"] is True


def test_old_schema_migrates_new_governance_and_correction_columns(tmp_path):
    import sqlite3
    from app.database import Database

    path = tmp_path / "legacy.db"
    with sqlite3.connect(path) as conn:
        conn.executescript("""
        CREATE TABLE stores(id TEXT PRIMARY KEY,name TEXT,description TEXT,is_demo INTEGER,published_version INTEGER,draft_version INTEGER,created_at TEXT,updated_at TEXT);
        CREATE TABLE knowledge(id TEXT PRIMARY KEY,store_id TEXT,title TEXT,content TEXT,category TEXT,keywords TEXT,status TEXT,version INTEGER,created_at TEXT,updated_at TEXT,published_at TEXT,supersedes_id TEXT);
        CREATE TABLE conversations(id TEXT PRIMARY KEY,session_id TEXT,store_id TEXT,question TEXT,answer TEXT,status TEXT,citations TEXT,answer_mode TEXT,engine TEXT,created_at TEXT);
        CREATE TABLE corrections(id TEXT PRIMARY KEY,conversation_id TEXT,question TEXT,original_answer TEXT,corrected_answer TEXT,note TEXT,status TEXT,created_at TEXT,approved_at TEXT,approved_knowledge_id TEXT);
        """)
    db = Database(path)
    with db.connect() as conn:
        knowledge_columns = {row["name"] for row in conn.execute("PRAGMA table_info(knowledge)")}
        correction_columns = {row["name"] for row in conn.execute("PRAGMA table_info(corrections)")}
    assert {"expires_at", "conflict_key", "source_conversation_id", "source_correction_id"} <= knowledge_columns
    assert "store_id" in correction_columns
