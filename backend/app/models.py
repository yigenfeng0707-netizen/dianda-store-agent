"""API 输入输出契约；所有事实回答均受相同结构约束。"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, field_validator


class APIModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


def clean_text(value: str, max_length: int = 4000) -> str:
    value = value.strip()
    if not value:
        raise ValueError("文本不能为空")
    if len(value) > max_length:
        raise ValueError(f"文本不能超过 {max_length} 个字符")
    return value


KNOWLEDGE_CATEGORY_ALIASES = {
    "菜单": "menu", "营业时间": "hours", "地址": "address", "配送": "delivery",
    "预订": "reservation", "停车": "parking", "发票": "invoice",
    "政策": "policy", "服务": "service", "其他": "other",
}


def validate_iso_date(value: str) -> str:
    try:
        parsed = datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError as exc:
        raise ValueError("日期必须为有效的 YYYY-MM-DD") from exc
    if parsed.isoformat() != value:
        raise ValueError("日期必须为有效的 YYYY-MM-DD")
    return value


def validate_expiry(value: str | None) -> str | None:
    if value is None:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("expires_at 必须为带时区的 ISO 8601 时间") from exc
    if parsed.tzinfo is None:
        raise ValueError("expires_at 必须带时区，例如 2026-12-31T23:59:59+08:00")
    return parsed.astimezone(timezone.utc).isoformat()


def validate_conflict_key(value: str | None) -> str | None:
    if value is None:
        return None
    value = clean_text(value, 80)
    return value


class KnowledgeCreate(APIModel):
    title: str = Field(min_length=1, max_length=120)
    content: str = Field(min_length=1, max_length=8000)
    category: str = Field(default="other", min_length=1, max_length=40)
    keywords: list[str] = Field(default_factory=list, max_length=30)
    expires_at: str | None = None
    conflict_key: str | None = Field(default=None, max_length=80)

    _validate_expiry = field_validator("expires_at")(validate_expiry)
    _validate_conflict = field_validator("conflict_key")(validate_conflict_key)

    @field_validator("title", "content")
    @classmethod
    def validate_text(cls, value: str) -> str:
        return clean_text(value)

    @field_validator("category")
    @classmethod
    def validate_category(cls, value: str) -> str:
        value = KNOWLEDGE_CATEGORY_ALIASES.get(value.strip(), value.strip())
        allowed = {"menu", "hours", "address", "delivery", "reservation", "parking", "invoice", "policy", "service", "other"}
        if value not in allowed:
            raise ValueError("未知知识分类")
        return value

    @field_validator("keywords")
    @classmethod
    def validate_keywords(cls, values: list[str]) -> list[str]:
        return list(dict.fromkeys(clean_text(v, 60) for v in values))


class KnowledgeUpdate(APIModel):
    title: str | None = Field(default=None, min_length=1, max_length=120)
    content: str | None = Field(default=None, min_length=1, max_length=8000)
    category: str | None = Field(default=None, validation_alias=AliasChoices("category", "category_name"), max_length=40)
    keywords: list[str] | None = Field(default=None, max_length=30)
    expires_at: str | None = None
    conflict_key: str | None = Field(default=None, max_length=80)
    change_note: str | None = Field(default=None, max_length=500)

    _validate_expiry = field_validator("expires_at")(validate_expiry)
    _validate_conflict = field_validator("conflict_key")(validate_conflict_key)

    @field_validator("title", "content")
    @classmethod
    def validate_text(cls, value: str | None) -> str | None:
        return clean_text(value) if value is not None else None

    @field_validator("category")
    @classmethod
    def validate_category(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = KNOWLEDGE_CATEGORY_ALIASES.get(value.strip(), value.strip())
        allowed = {"menu", "hours", "address", "delivery", "reservation", "parking", "invoice", "policy", "service", "other"}
        if value not in allowed:
            raise ValueError("未知知识分类")
        return value


class KnowledgeOut(APIModel):
    id: str
    title: str
    content: str
    category: str
    keywords: list[str]
    version: int
    status: Literal["draft", "published"]
    created_at: str
    updated_at: str
    published_at: str | None = None
    supersedes_id: str | None = None
    source_conversation_id: str | None = None
    source_correction_id: str | None = None
    store_id: str | None = None
    expires_at: str | None = None
    conflict_key: str | None = None


class StoreOut(APIModel):
    id: str
    name: str
    description: str
    is_demo: bool
    published_version: int
    draft_version: int
    knowledge_count: int
    updated_at: str


class ChatRequest(APIModel):
    message: str = Field(min_length=1, max_length=1000)
    session_id: str | None = Field(default=None, min_length=1, max_length=80)
    store_id: str = Field(default="store-demo", min_length=1, max_length=80, pattern=r"^[a-zA-Z0-9_-]+$")

    @field_validator("message")
    @classmethod
    def validate_message(cls, value: str) -> str:
        return clean_text(value, 1000)


class Citation(APIModel):
    id: str
    title: str
    snippet: str
    category: str
    version: int


class ChatResponse(APIModel):
    id: str
    session_id: str
    store_id: str = "store-demo"
    answer: str
    status: Literal["answered", "needs_human", "blocked", "error"]
    citations: list[Citation]
    needs_human: bool
    mode: Literal["demo", "live"]
    engine: str
    fallback: bool = False
    fallback_reason: str | None = None
    created_at: str


class ConversationMessage(APIModel):
    id: str
    session_id: str
    question: str
    answer: str
    status: str
    citations: list[Citation]
    mode: str
    created_at: str


class CorrectionCreate(APIModel):
    corrected_answer: str = Field(min_length=1, max_length=4000)
    note: str | None = Field(default=None, max_length=500)

    @field_validator("corrected_answer")
    @classmethod
    def validate_answer(cls, value: str) -> str:
        return clean_text(value, 4000)


class CorrectionOut(APIModel):
    id: str
    store_id: str | None = None
    conversation_id: str
    question: str
    original_answer: str
    corrected_answer: str
    note: str | None
    status: Literal["pending", "approved"]
    created_at: str
    approved_at: str | None = None
    approved_knowledge_id: str | None = None


class HealthOut(APIModel):
    status: Literal["ok"]
    service: str
    version: str
    mode: Literal["demo", "live"]
    engine: str
    is_demo: bool
    time: datetime


class PrivacyOut(APIModel):
    title: str
    is_demo: bool
    data_stored: list[str]
    purpose: str
    retention: str
    deletion: str
    external_model: dict
    commitments: list[str]


class PublishResponse(APIModel):
    published_version: int
    draft_version: int
    published_count: int
    message: str


class BriefOut(APIModel):
    title: str
    is_demo: bool
    data_source: str
    source: Literal["imported", "demo"]
    period: str
    metrics: dict
    top_questions: list[dict]
    action_items: list[str]
    disclaimer: str


class AgentAskRequest(APIModel):
    store_id: str = Field(default="store-demo", pattern=r"^[a-zA-Z0-9_-]+$")
    question: str = Field(min_length=1, max_length=1000)
    session_id: str | None = Field(default=None, min_length=1, max_length=80)


class ImpactEstimateRequest(APIModel):
    period_days: int = Field(ge=1, le=366)
    daily_questions: float = Field(gt=0, le=1000000)
    seconds_per_question: float = Field(gt=0, le=86400)
    automation_rate: float = Field(ge=0, le=1)
