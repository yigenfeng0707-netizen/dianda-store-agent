"""模型适配层：真实调用仅使用 httpx，输出经结构与事实双重复核。"""

from __future__ import annotations

import json
import re
from typing import Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .config import Settings
from .grounding import compose_demo_answer, entity_alignment, make_citation, retrieve, risk_level

MODEL_JSON_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["answer", "citation_ids", "needs_human"],
    "properties": {
        "answer": {"type": "string", "minLength": 1, "maxLength": 2500},
        "citation_ids": {
            "type": "array", "minItems": 1, "maxItems": 4,
            "items": {"type": "string", "pattern": "^k-[a-zA-Z0-9_-]+$"},
        },
        "needs_human": {"type": "boolean"},
    },
}

SYSTEM_PROMPT = """你是“店答”，只根据提供的已发布门店知识回答顾客。
规则：
1. 只能使用 knowledge 中的事实，不得补充价格、营业时间、库存、配送、优惠、赔偿等未提供信息。
2. 每个事实性结论必须引用 citation_ids 中对应知识 id。
3. 信息不足、知识冲突或涉及高风险事项时，needs_human=true，回答只说明需要店主确认。
4. 不承诺疗效、食品安全、赔偿、退款或过敏安全，不输出违法或侮辱内容。
5. 仅输出 JSON，不要 Markdown。格式：{"answer":"...","citation_ids":["k-..."],"needs_human":false}
"""


class ModelAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    answer: str = Field(min_length=1, max_length=2500)
    citation_ids: list[str] = Field(default_factory=list, max_length=4)
    needs_human: bool


class ModelFailure(Exception):
    pass


def _extract_json(content: str) -> dict:
    try:
        return json.loads(content)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", content, re.S)
        if not match:
            raise ModelFailure("模型未返回 JSON")
        try:
            return json.loads(match.group(0))
        except json.JSONDecodeError as exc:
            raise ModelFailure("模型 JSON 无法解析") from exc


def _unsupported_claim(answer: str, source_text: str) -> bool:
    """高风险事实复核：模型不得引入材料外的数字、保证词或确定结论。"""
    forbidden_guarantees = r"保证|百分百|一定(能|可以|没)|绝对安全|零风险|无需担心|肯定"
    if re.search(forbidden_guarantees, answer) and not re.search(forbidden_guarantees, source_text):
        return True
    source_numbers = set(re.findall(r"\d+(?:\.\d+)?", source_text))
    answer_numbers = set(re.findall(r"\d+(?:\.\d+)?", answer))
    if answer_numbers - source_numbers:
        return True
    return False


def validate_model_answer(raw: dict, question: str, candidates: list[dict]) -> dict:
    """Pydantic 结构校验 + 引用/检索/高风险业务校验。"""
    try:
        parsed = ModelAnswer.model_validate(raw)
    except ValidationError as exc:
        raise ModelFailure("模型输出不符合 JSON Schema") from exc
    if parsed.needs_human:
        return {
            "answer": "这个问题需要店主进一步确认，当前资料不足以给出可靠承诺。",
            "status": "needs_human", "citations": [], "needs_human": True,
        }
    if not parsed.citation_ids or not parsed.answer.strip():
        raise ModelFailure("事实回答缺少引用或内容为空")
    by_id = {item["id"]: item for item in candidates}
    if len(set(parsed.citation_ids)) != len(parsed.citation_ids):
        raise ModelFailure("模型返回重复引用")
    missing = [cid for cid in parsed.citation_ids if cid not in by_id]
    if missing:
        raise ModelFailure("模型引用了未检索或未发布知识")
    cited = [by_id[cid] for cid in parsed.citation_ids]
    if not entity_alignment(question, cited):
        raise ModelFailure("模型引用与问题实体不一致，禁止跨实体回答")
    source_text = "\n".join(f"{i['title']} {i['content']}" for i in cited)
    answer_compact = re.sub(r"[，。；：、！？\s]", "", parsed.answer)
    source_contents = [re.sub(r"[，。；：、！？\s]", "", item["content"]) for item in cited]
    if any(content and content not in answer_compact for content in source_contents):
        # 严格 grounding：自然语言润色容易引入无依据承诺，MVP 要求回答
        # 逐字包含引用原文；不满足时直接降级到确定性拼接。
        raise ModelFailure("模型回答未逐字包含引用原文，无法完成事实复核")
    if _unsupported_claim(parsed.answer, source_text):
        raise ModelFailure("模型回答包含知识外数字或高风险保证")
    risk, _ = risk_level(question)
    if risk in {"high", "blocked"}:
        return {
            "answer": "涉及安全或高风险事项，需要店主人工核实处理。",
            "status": "needs_human", "citations": [], "needs_human": True,
        }
    return {
        "answer": parsed.answer.strip(),
        "status": "answered",
        "citations": [make_citation(item) for item in cited],
        "needs_human": False,
    }


def build_response(*, question: str, response_id: str, session_id: str, created_at: str,
                   knowledge: list[dict], settings: Settings, force_demo: bool = False) -> dict:
    base = {
        "id": response_id, "session_id": session_id, "answer": "", "status": "answered",
        "citations": [], "needs_human": False, "mode": settings.mode,
        "engine": settings.engine, "fallback": False, "fallback_reason": None,
        "question": question, "created_at": created_at,
        "store_id": getattr(settings, "default_store_id", "store-demo"),
    }
    risk, reason = risk_level(question)
    if risk == "blocked":
        base.update(answer="抱歉，无法回答违法、暴力或侮辱性问题。如需门店服务，请咨询店主。", status="blocked", needs_human=True)
        return base
    if risk == "high":
        base.update(
            answer=f"这个问题涉及{reason.removeprefix('涉及')}，店答不能自行确认或承诺，已为您标记为需要店主人工处理。",
            status="needs_human", needs_human=True,
        )
        return base
    retrieval = retrieve(question, knowledge)
    base["mode"] = "demo" if force_demo else settings.mode
    base["engine"] = "deterministic-demo-v1" if force_demo else settings.engine
    if not retrieval.items:
        base.update(answer="当前已发布资料中没有找到可靠依据，需要店主确认后再回复您。", status="needs_human", needs_human=True)
        return base
    if re.search(r"招牌|推荐", question) and not re.search(r"多少钱|价格|售价", question):
        base.update(
            answer="已发布资料未明确说明招牌菜或完整菜单推荐，需要店主确认，避免擅自推荐。",
            status="needs_human", needs_human=True,
        )
        return base
    if risk == "medium":
        base.update(
            answer="优惠、库存等信息属于动态经营情况，当前已发布资料不足以确认，需要店主人工核实。",
            status="needs_human", needs_human=True, citations=[],
        )
        return base
    if settings.live_enabled and not force_demo:
        try:
            payload = {
                "question": question,
                "knowledge": [
                    {"id": item["id"], "title": item["title"], "content": item["content"], "category": item["category"]}
                    for item in retrieval.items
                ],
            }
            response = httpx.post(
                f"{settings.openai_base_url.rstrip('/')}/chat/completions",
                headers={"Authorization": f"Bearer {settings.openai_api_key}"},
                json={
                    "model": settings.openai_model,
                    "temperature": 0,
                    "response_format": {"type": "json_object"},
                    "messages": [
                        {"role": "system", "content": SYSTEM_PROMPT},
                        {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
                    ],
                },
                timeout=settings.model_timeout_seconds,
            )
            response.raise_for_status()
            data = response.json()
            content = data["choices"][0]["message"]["content"]
            if isinstance(content, list):
                content = "".join(part.get("text", "") for part in content if isinstance(part, dict))
            validated = validate_model_answer(_extract_json(content), question, retrieval.items)
            base.update(validated)
            return base
        except Exception as exc:
            # 不记录请求内容/密钥；只记录异常类型用于运维。
            base.update(
                mode="demo", engine="deterministic-demo-v1", fallback=True,
                fallback_reason=f"真实模型调用或校验失败（{type(exc).__name__}），已降级为演示引擎。",
            )
            if risk == "medium":
                base.update(
                    answer="优惠或库存属于动态信息，当前已发布资料不足以确认，需要店主人工核实。",
                    status="needs_human", needs_human=True, citations=[],
                )
                return base
    if retrieval.intent == "menu" and risk == "medium":
        # 优惠/库存等动态承诺即便匹配菜单，也不得自动承诺。
        base.update(answer="优惠或库存属于动态信息，当前已发布资料不足以确认，需要店主人工核实。", status="needs_human", needs_human=True)
        return base
    base.update(
        answer=compose_demo_answer(question, retrieval.items, retrieval),
        status="answered",
        citations=[make_citation(item) for item in retrieval.items],
    )
    return base
