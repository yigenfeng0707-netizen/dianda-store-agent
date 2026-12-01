"""环境变量配置。未完整配置真实模型时始终使用确定性演示引擎。"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Settings:
    database_path: Path
    openai_api_key: str | None
    openai_base_url: str | None
    openai_model: str | None
    model_timeout_seconds: float
    force_demo: bool = False
    admin_token: str | None = None
    public_docs: bool = True
    chat_rate_limit_per_session: int = 20
    chat_rate_limit_per_ip: int = 60
    cors_origins: tuple[str, ...] = field(default_factory=lambda: ("http://localhost:5173", "http://127.0.0.1:5173"))

    @classmethod
    def from_env(cls) -> "Settings":
        configured = bool(os.getenv("OPENAI_API_KEY", "").strip())
        base = os.getenv("OPENAI_BASE_URL", "").strip() or None
        model = os.getenv("OPENAI_MODEL", "").strip() or None
        timeout = float(os.getenv("OPENAI_TIMEOUT_SECONDS", "12"))
        docs_value = os.getenv("DIANDA_PUBLIC_DOCS")
        raw_origins = os.getenv("DIANDA_CORS_ORIGINS")
        origins = tuple(
            dict.fromkeys(origin.strip().rstrip("/") for origin in raw_origins.split(",") if origin.strip())
        ) if raw_origins is not None else ("http://localhost:5173", "http://127.0.0.1:5173")
        return cls(
            database_path=Path(os.getenv("DIANDA_DB_PATH", str(BASE_DIR / "data" / "dianda.db"))).resolve(),
            openai_api_key=os.getenv("OPENAI_API_KEY", "").strip() or None,
            openai_base_url=base,
            openai_model=model,
            model_timeout_seconds=max(1.0, min(timeout, 30.0)),
            cors_origins=origins,
            force_demo=os.getenv("DIANDA_FORCE_DEMO", "").lower() in {"1", "true", "yes"},
            admin_token=os.getenv("DIANDA_ADMIN_TOKEN", "").strip() or None,
            # 默认本地开放；显式 false 时关闭 docs/redoc/openapi。
            public_docs=docs_value.strip().lower() not in {"0", "false", "no"} if docs_value is not None else True,
        )

    @property
    def live_enabled(self) -> bool:
        return bool(self.openai_api_key and self.openai_base_url and self.openai_model)

    @property
    def mode(self) -> str:
        return "live" if self.live_enabled and not self.force_demo else "demo"

    @property
    def engine(self) -> str:
        return "openai-compatible" if self.live_enabled and not self.force_demo else "deterministic-demo-v1"
