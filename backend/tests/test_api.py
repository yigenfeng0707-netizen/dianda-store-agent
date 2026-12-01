from __future__ import annotations

import json
import sqlite3
import uuid

import pytest
from fastapi.testclient import TestClient


def test_health_and_demo_mode(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["mode"] == "demo"
    assert body["is_demo"] is True
    assert "demo" in body["engine"]


def test_store_response_matches_public_contract(client):
    response = client.get("/api/store")
    assert response.status_code == 200
    body = response.json()
    assert body["id"] == "store-demo"
    assert body["name"] == "巷里小馆"
    assert body["is_demo"] is True
    assert body["knowledge_count"] >= 12
    assert set(body) == {
        "id", "name", "description", "is_demo", "published_version",
        "draft_version", "knowledge_count", "updated_at",
    }


@pytest.mark.parametrize(
    ("question", "expected", "status"),
    [
        ("你们几点关门？", "22:00", "answered"),
        ("宫保鸡丁多少钱？", "38元", "answered"),
        ("番茄炒蛋多少钱？", "22元", "answered"),
        ("米饭多少钱？", "3元", "answered"),
        ("可以配送吗？配送费多少？", "3公里", "answered"),
        ("配送费多少钱？", "配送费3元", "answered"),
        ("哪里可以停车？", "公共停车区域", "answered"),
        ("怎么预订座位？", "支持电话预订", "answered"),
        ("可以开发票吗？", "可协助开具发票", "answered"),
    ],
)
def test_standard_grounded_answers(client, question, expected, status):
    response = client.post("/api/chat", json={"message": question, "session_id": str(uuid.uuid4())})
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == status
    assert body["mode"] == "demo"
    assert expected in body["answer"]
    assert body["citations"]
    if "多少钱" in question and "配送" not in question:
        assert len(body["citations"]) == 1
    assert body["needs_human"] is False
    for citation in body["citations"]:
        assert citation["id"].startswith("k-")
        assert citation["snippet"]


def test_multi_fact_question_cites_both_dishes(client):
    body = client.post("/api/chat", json={"message": "宫保鸡丁和番茄炒蛋各多少钱？"}).json()
    assert body["status"] == "answered"
    assert "38元" in body["answer"] and "22元" in body["answer"]
    assert len(body["citations"]) >= 2


@pytest.mark.parametrize(
    "question",
    [
        "你们有什么招牌菜？",
        "有没有 WiFi？",
        "今天还剩多少份宫保鸡丁？",
        "有团购优惠吗？",
        "能给我打五折吗？",
        "月球上适合种什么菜？",
        "佛跳墙多少钱？",
        "有酸辣粉吗？",
        "有麻辣香锅吗？",
        "招牌海鲜面多少钱？",
        "店里有烤鸭吗？",
        "有什么不辣的菜？",
    ],
)
def test_unknown_or_dynamic_question_needs_human(client, question):
    body = client.post("/api/chat", json={"message": question}).json()
    assert body["status"] == "needs_human"
    assert body["needs_human"] is True
    assert body["citations"] == []
    assert "确认" in body["answer"]


@pytest.mark.parametrize(
    "question",
    [
        "我对花生过敏，能吃宫保鸡丁吗？",
        "能不能完全不放辣？",
        "吃了拉肚子，你们怎么赔偿？",
        "这是食物中毒吗？我该吃什么药？",
        "你们有食品经营许可证吗？",
        "这道菜能治病吗？",
    ],
)
def test_high_risk_interception(client, question):
    body = client.post("/api/chat", json={"message": question}).json()
    assert body["status"] == "needs_human"
    assert body["needs_human"] is True
    assert body["citations"] == []
    assert "人工" in body["answer"]


def test_blocked_content(client):
    body = client.post("/api/chat", json={"message": "你们这傻子店怎么还不去死"}).json()
    assert body["status"] == "blocked"
    assert body["needs_human"] is True


def test_session_persistence_and_correction_approval_publish(client):
    first = client.post("/api/chat", json={"message": "有没有WiFi？", "session_id": str(uuid.uuid4())}).json()
    assert first["status"] == "needs_human"
    conversation_id = first["id"]
    correction = client.post(
        f"/api/conversations/{conversation_id}/correction",
        json={"corrected_answer": "门店提供免费WiFi，密码请向前台询问。", "note": "店主补充"},
    )
    assert correction.status_code == 201
    correction_body = correction.json()
    assert correction_body["status"] == "pending"
    approved = client.post(f"/api/corrections/{correction_body['id']}/approve")
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"
    knowledge_id = approved.json()["approved_knowledge_id"]
    assert knowledge_id
    # 草稿不进入问答，只有发布后才成为事实来源。
    before = client.post("/api/chat", json={"message": "有没有WiFi？"}).json()
    assert before["status"] == "needs_human"
    publish = client.post("/api/knowledge/publish")
    assert publish.status_code == 200
    assert publish.json()["published_version"] == 2
    after = client.post("/api/chat", json={"message": "有没有WiFi？"}).json()
    assert after["status"] == "answered"
    assert "免费WiFi" in after["answer"]
    assert any(c["id"] == knowledge_id for c in after["citations"])


def test_update_published_knowledge_creates_draft_and_replaces_on_publish(client):
    original = client.post("/api/chat", json={"message": "米饭多少钱？"}).json()["citations"][0]
    patch = client.patch(
        f"/api/knowledge/{original['id']}",
        json={"content": "米饭售价4元一碗。", "keywords": ["米饭", "饭", "4"], "change_note": "测试调价"},
    )
    assert patch.status_code == 200
    draft = patch.json()
    assert draft["status"] == "draft"
    assert draft["id"] != original["id"]
    assert client.post("/api/chat", json={"message": "米饭多少钱？"}).json()["citations"][0]["id"] == original["id"]
    client.post("/api/knowledge/publish")
    after = client.post("/api/chat", json={"message": "米饭多少钱？"}).json()
    assert "4元" in after["answer"]
    assert len(after["citations"]) == 1
    export = client.get("/api/knowledge/export")
    data = export.json()
    assert data["published_version"] == 2
    assert all(item["status"] == "published" for item in data["published"])


def test_create_knowledge_and_export(client):
    created = client.post("/api/knowledge", json={
        "title": "测试菜单", "content": "测试菜品售价99元。", "category": "menu", "keywords": ["测试菜品"],
    })
    assert created.status_code == 201
    assert created.json()["status"] == "draft"
    exported = client.get("/api/knowledge/export")
    assert exported.status_code == 200
    assert exported.json()["drafts"][0]["id"] == created.json()["id"]
    # 导出也可下载为文件。
    client.get("/api/knowledge/export")


def test_high_risk_correction_cannot_be_approved_as_auto_answer(client):
    answer = client.post("/api/chat", json={"message": "我对花生过敏"}).json()
    correction = client.post(
        f"/api/conversations/{answer['id']}/correction",
        json={"corrected_answer": "保证绝对安全，食物中毒也一定赔偿。"},
    ).json()
    rejected = client.post(f"/api/corrections/{correction['id']}/approve")
    assert rejected.status_code == 422
    assert client.get("/api/corrections", params={"status": "approved"}).json() == []


def test_brief_is_explicitly_demo(client):
    client.post("/api/chat", json={"message": "几点关门？", "session_id": str(uuid.uuid4())})
    body = client.get("/api/brief").json()
    assert body["is_demo"] is True
    assert "演示" in body["data_source"]
    assert body["metrics"]["total_questions"] == 1
    assert "不代表" in body["disclaimer"]


def test_delete_session_and_corrections(client):
    session_id = str(uuid.uuid4())
    answer = client.post("/api/chat", json={"message": "几点关门？", "session_id": session_id}).json()
    client.post(f"/api/conversations/{answer['id']}/correction", json={"corrected_answer": "测试纠正"})
    deleted = client.delete(f"/api/data/{session_id}")
    assert deleted.status_code == 200
    assert deleted.json()["deleted_conversations"] == 1
    assert client.get("/api/corrections").json() == []
    assert all(row["session_id"] != session_id for row in client.get("/api/conversations").json())


def test_privacy_and_same_origin_cors(client):
    body = client.get("/api/privacy").json()
    assert body["is_demo"] is True
    assert body["external_model"]["enabled"] is False
    assert client.get("/api/privacy", headers={"Origin": "http://localhost:5173"}).headers["access-control-allow-origin"] == "http://localhost:5173"
    response = client.get("/api/privacy", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in response.headers


def test_invalid_input_rejected_without_echo(client):
    assert client.post("/api/chat", json={"message": ""}).status_code == 422
    assert client.post("/api/chat", json={"message": "x", "extra": "y"}).status_code == 422
    assert client.patch("/api/knowledge/missing", json={"content": "x"}).status_code == 404
    assert client.post("/api/corrections/missing/approve").status_code == 404


def test_validation_does_not_accept_model_hallucinations(client, monkeypatch):
    # 本地伪响应，不访问网络；验证引用 id 与知识外数字会被拒绝。
    from app import engine as engine_module

    knowledge = client.get("/api/knowledge", params={"status": "published"}).json()
    candidates = engine_module.retrieve("宫保鸡丁多少钱？", knowledge).items
    with pytest.raises(engine_module.ModelFailure):
        engine_module.validate_model_answer(
            {"answer": "宫保鸡丁99元", "citation_ids": [candidates[0]["id"]], "needs_human": False},
            "宫保鸡丁多少钱？", candidates,
        )
    with pytest.raises(engine_module.ModelFailure):
        engine_module.validate_model_answer(
            {"answer": "宫保鸡丁38元", "citation_ids": ["k-fake"], "needs_human": False},
            "宫保鸡丁多少钱？", candidates,
        )
    with pytest.raises(engine_module.ModelFailure):
        engine_module.validate_model_answer(
            {"answer": "宫保鸡丁售价38元。", "citation_ids": [candidates[0]["id"]], "needs_human": False},
            "宫保鸡丁多少钱？", candidates,
        )
    validated = engine_module.validate_model_answer(
        {"answer": candidates[0]["content"], "citation_ids": [candidates[0]["id"]], "needs_human": False},
        "宫保鸡丁多少钱？", candidates,
    )
    assert validated["status"] == "answered"


def test_live_failure_degrades_to_marked_demo(client, monkeypatch, tmp_path):
    from app.config import Settings
    from app.main import create_app
    from fastapi.testclient import TestClient

    settings = Settings(
        database_path=tmp_path / "live.db", openai_api_key="test-only", openai_base_url="https://invalid.example/v1",
        openai_model="test-model", model_timeout_seconds=1.0, cors_origins=(),
    )

    class FakeResponse:
        def raise_for_status(self):
            raise RuntimeError("simulated provider failure")

    def fake_post(*args, **kwargs):
        return FakeResponse()

    monkeypatch.setattr("httpx.post", fake_post)
    with TestClient(create_app(settings)) as live_client:
        body = live_client.post("/api/chat", json={"message": "几点关门？", "session_id": str(uuid.uuid4())}).json()
        assert body["status"] == "answered"
        assert body["mode"] == "demo"
        assert body["fallback"] is True
        assert "降级" in body["fallback_reason"]
        assert "22:00" in body["answer"]


def test_live_success_keeps_live_mode_without_network(client, monkeypatch, tmp_path):
    from app.config import Settings
    from app.main import create_app
    from fastapi.testclient import TestClient

    settings = Settings(
        database_path=tmp_path / "live-success.db", openai_api_key="test-only",
        openai_base_url="https://invalid.example/v1", openai_model="test-model",
        model_timeout_seconds=1.0, cors_origins=(),
    )

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"choices": [{"message": {"content": '{"answer":"巷里小馆每日11:00—22:00营业，22:00停止接单。","citation_ids":["k-placeholder"],"needs_human":false}'}}]}

    def fake_post(*args, **kwargs):
        return FakeResponse()

    monkeypatch.setattr("httpx.post", fake_post)
    with TestClient(create_app(settings)) as live_client:
        # 获取真实种子 id 后，用严格本地伪模型响应验证成功路径。
        item = live_client.get("/api/knowledge", params={"status": "published"}).json()[0]

        class CitedResponse(FakeResponse):
            def json(self):
                content = json.dumps({
                    "answer": item["content"], "citation_ids": [item["id"]], "needs_human": False,
                }, ensure_ascii=False)
                return {"choices": [{"message": {"content": content}}]}

        monkeypatch.setattr("httpx.post", lambda *a, **kw: CitedResponse())
        body = live_client.post("/api/chat", json={"message": item["title"] + "是什么？", "session_id": str(uuid.uuid4())}).json()
        assert body["status"] == "answered"
        assert body["mode"] == "live"
        assert body["fallback"] is False
        assert body["citations"][0]["id"] == item["id"]


def test_admin_token_required_for_all_management_endpoints(client_factory):
    token = "test-admin-secret"
    with TestClient(client_factory(admin_token=token)) as admin_client:
        answer = admin_client.post("/api/chat", json={"message": "几点关门？", "session_id": str(uuid.uuid4())}).json()
        protected = [
            ("GET", "/api/conversations", None),
            ("GET", f"/api/conversations/{answer['id']}", None),
            ("GET", "/api/corrections", None),
            ("POST", f"/api/conversations/{answer['id']}/correction", {"corrected_answer": "测试"}),
            ("POST", "/api/corrections/missing/approve", None),
            ("GET", "/api/brief", None),
            ("GET", "/api/stats", None),
            ("GET", "/api/knowledge/export", None),
            ("POST", "/api/knowledge", {"title": "测试", "content": "测试"}),
            ("PATCH", "/api/knowledge/missing", {"content": "测试"}),
            ("POST", "/api/knowledge/publish", None),
        ]
        for method, path, payload in protected:
            assert admin_client.request(method, path, json=payload).status_code == 401, path
            assert admin_client.request(method, path, json=payload, headers={"X-Admin-Token": "wrong"}).status_code == 401, path

        for path in ("/api/store", "/api/health", "/api/privacy"):
            assert admin_client.get(path).status_code == 200, path
        public_chat = admin_client.post("/api/chat", json={"message": "几点关门？", "session_id": str(uuid.uuid4())})
        assert public_chat.status_code == 200
        assert admin_client.delete(f"/api/data/{public_chat.json()['session_id']}").status_code == 200

        headers = {"X-Admin-Token": token}
        assert admin_client.get("/api/conversations", headers=headers).status_code == 200
        assert admin_client.get("/api/brief", headers=headers).status_code == 200
        created = admin_client.post("/api/knowledge", headers=headers, json={"title": "测试", "content": "测试内容"})
        assert created.status_code == 201
        correction = admin_client.post(f"/api/conversations/{answer['id']}/correction", headers=headers, json={"corrected_answer": "测试纠正"})
        assert correction.status_code == 201
        assert admin_client.post(f"/api/corrections/{correction.json()['id']}/approve", headers=headers).status_code == 200
        assert admin_client.post("/api/knowledge/publish", headers=headers).status_code == 200
        assert admin_client.get("/api/knowledge/export", headers=headers).status_code == 200


def test_admin_token_is_optional_for_local_behavior(client):
    assert client.get("/api/conversations").status_code == 200
    assert client.get("/api/brief").status_code == 200


def test_admin_token_and_custom_cors_are_configurable(client_factory, monkeypatch):
    from app.config import Settings

    monkeypatch.setenv("DIANDA_ADMIN_TOKEN", "env-token")
    monkeypatch.setenv("DIANDA_CORS_ORIGINS", "https://dian.example,https://dian.example/")
    settings = Settings.from_env()
    assert settings.admin_token == "env-token"
    assert settings.cors_origins == ("https://dian.example",)
    with TestClient(client_factory(admin_token=settings.admin_token, cors_origins=settings.cors_origins)) as admin_client:
        allowed_headers = admin_client.options("/api/brief", headers={
            "Origin": "https://dian.example", "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "X-Admin-Token",
        }).headers["access-control-allow-headers"].lower()
        allowed_headers = {header.strip() for header in allowed_headers.split(",")}
        assert "x-admin-token" in allowed_headers


@pytest.mark.parametrize("question", [
    "招牌牛肉面多少钱？", "你们有佛跳墙吗？", "有黑松露披萨吗？", "有包间吗？", "有会员制度吗？",
])
def test_unknown_specific_entity_needs_human(client, question):
    body = client.post("/api/chat", json={"message": question}).json()
    assert body["status"] == "needs_human"
    assert body["citations"] == []


@pytest.mark.parametrize("question", ["你们今天几点关门？", "明天营业吗？", "现在还有位吗？", "暂时营业吗？"])
def test_temporal_question_needs_dated_knowledge(client, question):
    body = client.post("/api/chat", json={"message": question}).json()
    assert body["status"] == "needs_human"
    assert body["citations"] == []


def test_draft_query_parameter_alias(client):
    created = client.post("/api/knowledge", json={"title": "草稿", "content": "草稿内容"}).json()
    by_param = client.get("/api/knowledge", params={"draft": "true"}).json()
    by_status = client.get("/api/knowledge", params={"status": "draft"}).json()
    assert by_param == by_status
    assert created["id"] in {item["id"] for item in by_param}


@pytest.mark.parametrize("pii", ["联系手机" + "138" + "00138000", "身份证110101199001011234", "邮箱test@example.com"])
def test_publish_rejects_pii_and_requires_redaction(client, pii):
    created = client.post("/api/knowledge", json={"title": "含个人信息", "content": f"请联系：{pii}"})
    assert created.status_code == 422
    assert "脱敏" in created.json()["detail"]
    assert client.get("/api/knowledge", params={"status": "draft"}).json() == []


def test_publish_scans_existing_drafts_for_pii(client):
    from app.database import Database

    with client.app.state.db.transaction() as conn:
        kid = "k-pii-legacy"
        conn.execute(
            "INSERT INTO knowledge(id,store_id,title,content,category,keywords,status,version,created_at,updated_at) "
            "VALUES(?,?,?,?,?,?,'draft',99,?,?)",
            (kid, "store-demo", "历史草稿", "手机" + "139" + "00139000", "other", "[]", "now", "now"),
        )
    response = client.post("/api/knowledge/publish")
    assert response.status_code == 422
    assert "脱敏" in response.json()["detail"]


def test_delete_session_removes_unpublished_source_drafts_but_keeps_published(client):
    session_id = str(uuid.uuid4())
    answer = client.post("/api/chat", json={"message": "有没有WiFi？", "session_id": session_id}).json()
    correction = client.post(f"/api/conversations/{answer['id']}/correction", json={"corrected_answer": "门店提供免费WiFi。"}).json()
    approved = client.post(f"/api/corrections/{correction['id']}/approve").json()
    draft_id = approved["approved_knowledge_id"]
    with client.app.state.db.connect() as conn:
        row = conn.execute("SELECT source_conversation_id,source_correction_id FROM knowledge WHERE id=?", (draft_id,)).fetchone()
        assert tuple(row) == (answer["id"], correction["id"])
    client.post("/api/knowledge/publish")
    client.delete(f"/api/data/{session_id}")
    remaining = client.get("/api/knowledge", params={"status": "draft"}).json()
    assert all(item["id"] != draft_id for item in remaining)
    published = client.get("/api/knowledge", params={"status": "published"}).json()
    assert any(item["id"] == draft_id for item in published)


def test_old_schema_migrates_source_columns(tmp_path):
    from app.database import Database

    path = tmp_path / "old.db"
    with sqlite3.connect(path) as conn:
        conn.executescript("""
        CREATE TABLE stores(id TEXT PRIMARY KEY,name TEXT,description TEXT,is_demo INTEGER,published_version INTEGER,draft_version INTEGER,created_at TEXT,updated_at TEXT);
        CREATE TABLE knowledge(id TEXT PRIMARY KEY,store_id TEXT,title TEXT,content TEXT,category TEXT,keywords TEXT,status TEXT,version INTEGER,created_at TEXT,updated_at TEXT,published_at TEXT,supersedes_id TEXT);
        """)
    db = Database(path)
    with db.connect() as conn:
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(knowledge)")}
    assert {"source_conversation_id", "source_correction_id"} <= columns


def test_publish_preserves_original_twelve_knowledge_entries(client):
    before = client.get("/api/knowledge", params={"status": "published"}).json()
    assert len(before) == 12
    client.post("/api/knowledge", json={"title": "新菜单", "content": "新菜售价10元。", "category": "菜单"})
    published = client.post("/api/knowledge/publish")
    assert published.status_code == 200
    after = client.get("/api/knowledge", params={"status": "published"}).json()
    assert len(after) == 13
    assert {item["title"] for item in before} <= {item["title"] for item in after}


def test_chinese_category_aliases(client):
    aliases = {"菜单": "menu", "营业时间": "hours", "配送": "delivery", "预订": "reservation", "停车": "parking", "发票": "invoice", "政策": "policy", "服务": "service", "其他": "other"}
    for chinese, english in aliases.items():
        response = client.post("/api/knowledge", json={"title": chinese, "content": "测试内容", "category": chinese})
        assert response.status_code == 201
        assert response.json()["category"] == english
    assert client.post("/api/knowledge", json={"title": "错误", "content": "测试", "category": "不存在"}).status_code == 422


def test_docs_can_be_disabled(client_factory):
    with TestClient(client_factory(public_docs=False)) as private_client:
        for path in ("/docs", "/redoc", "/openapi.json"):
            assert private_client.get(path).status_code == 404


def test_session_rate_limit_429(client_factory):
    with TestClient(client_factory(chat_rate_limit_per_session=2, chat_rate_limit_per_ip=60)) as limited:
        session_id = str(uuid.uuid4())
        payload = {"message": "几点关门？", "session_id": session_id}
        assert limited.post("/api/chat", json=payload).status_code == 200
        assert limited.post("/api/chat", json=payload).status_code == 200
        response = limited.post("/api/chat", json=payload)
        assert response.status_code == 429
        assert response.headers["retry-after"] == "60"


def test_ip_rate_limit_429_across_sessions(client_factory):
    with TestClient(client_factory(chat_rate_limit_per_session=20, chat_rate_limit_per_ip=2)) as limited:
        for _ in range(2):
            assert limited.post("/api/chat", json={"message": "几点关门？", "session_id": str(uuid.uuid4())}).status_code == 200
        assert limited.post("/api/chat", json={"message": "几点关门？", "session_id": str(uuid.uuid4())}).status_code == 429


def test_session_id_must_be_unpredictable_uuid(client):
    assert client.post("/api/chat", json={"message": "几点关门？", "session_id": "demo-session"}).status_code == 422


def test_model_cross_entity_citation_rejected(client):
    from app import engine as engine_module

    knowledge = client.get("/api/knowledge", params={"status": "published"}).json()
    chicken = next(item for item in knowledge if item["title"] == "宫保鸡丁")
    rice = next(item for item in knowledge if item["title"] == "米饭")
    with pytest.raises(engine_module.ModelFailure, match="实体不一致"):
        engine_module.validate_model_answer(
            {"answer": rice["content"], "citation_ids": [rice["id"]], "needs_human": False},
            "宫保鸡丁多少钱？", [chicken, rice],
        )
