from __future__ import annotations

import os
import sys
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

# 测试必须隔离宿主环境密钥，绝不调用外部付费 API。
for key in ("OPENAI_API_KEY", "OPENAI_BASE_URL", "OPENAI_MODEL", "DIANDA_FORCE_DEMO", "DIANDA_ADMIN_TOKEN"):
    os.environ.pop(key, None)

from app.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402


@pytest.fixture()
def client(tmp_path):
    settings = Settings(
        database_path=tmp_path / "test.db",
        openai_api_key=None,
        openai_base_url=None,
        openai_model=None,
        model_timeout_seconds=1.0,
        cors_origins=("http://localhost:5173", "http://127.0.0.1:5173"),
    )
    app = create_app(settings)
    with TestClient(app) as test_client:
        original_post = test_client.post

        def post_with_session(path, *args, **kwargs):
            payload = kwargs.get("json")
            if path == "/api/chat" and isinstance(payload, dict) and payload.get("message") and not payload.get("session_id"):
                kwargs["json"] = {**payload, "session_id": str(uuid.uuid4())}
            return original_post(path, *args, **kwargs)

        test_client.post = post_with_session
        yield test_client


@pytest.fixture()
def client_factory(tmp_path):
    from app.config import Settings
    from app.main import create_app

    def factory(**overrides):
        values = dict(
            database_path=tmp_path / f"{uuid.uuid4().hex}.db",
            openai_api_key=None, openai_base_url=None, openai_model=None,
            model_timeout_seconds=1.0, cors_origins=("http://localhost:5173", "http://127.0.0.1:5173"),
        )
        values.update(overrides)
        app = create_app(Settings(**values))
        return app

    return factory
