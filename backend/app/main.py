"""店答 API：旧接口默认 store-demo，新接口显式支持门店与机器调用。"""

from __future__ import annotations

import json
import re
import secrets
import uuid
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, File, Header, HTTPException, Query, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response

from .business import BusinessImportError, business_insights, csv_template, parse_business_csv
from .config import Settings
from .database import Database, new_id, now_iso
from .engine import build_response
from .models import (
    AgentAskRequest, ChatRequest, ChatResponse, CorrectionCreate, CorrectionOut,
    HealthOut, ImpactEstimateRequest, KnowledgeCreate, KnowledgeOut, KnowledgeUpdate,
    PublishResponse, StoreOut,
)
from .rate_limit import ChatRateLimiter
from .safety import PIIDetected, ensure_no_pii

VERSION = "0.2.0"
STORE_PATTERN = r"^[a-zA-Z0-9_-]+$"
UUID_PATTERN = r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-4[0-9a-fA-F]{3}-[89abAB][0-9a-fA-F]{3}-[0-9a-fA-F]{12}"


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    db = Database(settings.database_path)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.db = db
        app.state.settings = settings
        yield

    app = FastAPI(
        title="店答 DianDa API", version=VERSION, lifespan=lifespan,
        docs_url="/docs" if settings.public_docs else None,
        redoc_url="/redoc" if settings.public_docs else None,
        openapi_url="/openapi.json" if settings.public_docs else None,
    )
    limiter = ChatRateLimiter(settings.chat_rate_limit_per_session, settings.chat_rate_limit_per_ip)
    app.add_middleware(
        CORSMiddleware, allow_origins=list(settings.cors_origins),
        allow_origin_regex=r"https?://(localhost|127\.0\.0\.1)(:\d+)?",
        expose_headers=["Retry-After"], allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "Authorization", "X-Admin-Token"],
    )

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(request: Request, exc: RequestValidationError):
        return JSONResponse(status_code=422, content={"detail": "请求参数不合法，请检查字段类型、格式与长度"})

    @app.exception_handler(PIIDetected)
    async def pii_error_handler(request: Request, exc: PIIDetected):
        return JSONResponse(status_code=422, content={"detail": str(exc)})

    def get_db() -> Database:
        return app.state.db

    def require_admin(x_admin_token: str | None = Header(default=None, alias="X-Admin-Token")) -> None:
        expected = settings.admin_token
        if expected and (x_admin_token is None or not secrets.compare_digest(x_admin_token.encode(), expected.encode())):
            raise HTTPException(401, "管理员令牌缺失或错误", headers={"WWW-Authenticate": 'AdminToken realm="dianda"'})

    def store_scope(store_id: str = "store-demo") -> str:
        if not re.fullmatch(STORE_PATTERN, store_id):
            raise HTTPException(422, "store_id 仅支持字母、数字、下划线与连字符")
        try:
            get_db().require_store(store_id)
        except KeyError as exc:
            raise HTTPException(404, "门店不存在") from exc
        return store_id

    def store_from_body(payload_store_id: str) -> str:
        return store_scope(payload_store_id)

    def run_grounded(payload: ChatRequest | AgentAskRequest) -> dict:
        store_id = store_scope(payload.store_id)
        session_id = payload.session_id or str(uuid.uuid4())
        if not re.fullmatch(UUID_PATTERN, session_id):
            raise HTTPException(422, "session_id 必须为不可猜测的 UUID v4")
        database = get_db()
        response = build_response(
            question=payload.message if isinstance(payload, ChatRequest) else payload.question,
            response_id=new_id("a"), session_id=session_id, created_at=now_iso(),
            knowledge=database.published_knowledge(store_id), settings=settings,
        )
        response["store_id"] = store_id
        try:
            database.add_conversation(session_id, response, store_id)
        except Exception as exc:
            response.update(answer="服务暂时无法保存本次会话，请稍后重试。该问题未形成可靠回答。",
                            status="error", citations=[], needs_human=True,
                            fallback_reason=f"会话持久化失败（{type(exc).__name__}）")
        return response

    @app.get("/api/health", response_model=HealthOut)
    def health():
        return {"status": "ok", "service": "dianda-backend", "version": VERSION,
                "mode": settings.mode, "engine": settings.engine, "is_demo": True, "time": now_iso()}

    @app.get("/api/stores", response_model=list[StoreOut])
    def list_stores():
        database = get_db()
        stores = database.list_stores()
        result = []
        for store in stores:
            details = database.get_store(store["id"])
            result.append({**{key: store[key] for key in StoreOut.model_fields if key != "knowledge_count"},
                           "is_demo": bool(store["is_demo"]),
                           "knowledge_count": details["published_count"] + details["draft_count"]})
        return result

    @app.get("/api/store", response_model=StoreOut)
    def get_store(store_id: str = Query(default="store-demo", pattern=STORE_PATTERN)):
        store = get_db().get_store(store_scope(store_id))
        store["knowledge_count"] = store["published_count"] + store["draft_count"]
        return {key: store[key] for key in StoreOut.model_fields if key in store}

    @app.get("/api/agent/capabilities")
    def agent_capabilities():
        return {
            "name": "店答 DianDa Agent", "api_version": VERSION, "protocol": "http-json",
            "authentication": {"read": "无令牌", "write": "X-Admin-Token 或 Authorization: Bearer <admin-token>"},
            "endpoints": {
                "GET /api/stores": "公开演示门店列表",
                "GET /api/store?store_id=": "门店公开信息；默认 store-demo",
                "GET /api/agent/capabilities": "本能力说明，不包含令牌、密钥或内部配置",
                "POST /api/agent/ask": "受门店隔离的 grounded 问答；仅写操作需管理员令牌",
                "POST /api/chat": "网页兼容问答；默认 store-demo",
            },
            "ask_request": {"store_id": "store-demo", "question": "几点关门？", "session_id": "UUID v4，可省略"},
            "response_contract": ["store_id", "session_id", "answer", "status", "citations", "needs_human", "mode", "engine"],
            "status_values": ["answered", "needs_human", "blocked", "error"],
            "grounding": "只使用当前门店已发布、未过期且无冲突的知识；事实回答附引用，否则转人工。",
            "limits": {"question_max_chars": 1000, "session_id": "不可猜测的 UUID v4", "rate_limit": "按会话与来源 IP 限流"},
            "write_operations": "知识、会话读取、纠正、发布、CSV 导入、简报与经营分析统一要求管理员令牌。",
            "disclaimer": "store-demo 与 store-b 均为演示门店，不是真实商户；demo 模式不是真实大模型结果。",
        }

    @app.post("/api/agent/ask", response_model=ChatResponse)
    def agent_ask(payload: AgentAskRequest, request: Request):
        chat_payload = ChatRequest(message=payload.question, session_id=payload.session_id, store_id=payload.store_id)
        session_id = payload.session_id or str(uuid.uuid4())
        client_ip = request.client.host if request.client else "unknown"
        if not limiter.allow(session_id, client_ip):
            raise HTTPException(429, "请求过于频繁，请稍后再试", headers={"Retry-After": "60"})
        response = run_grounded(chat_payload)
        return ChatResponse.model_validate({k: v for k, v in response.items() if k != "question"})

    @app.post("/api/chat", response_model=ChatResponse)
    def chat(payload: ChatRequest, request: Request):
        session_id = payload.session_id or str(uuid.uuid4())
        client_ip = request.client.host if request.client else "unknown"
        if not limiter.allow(session_id, client_ip):
            raise HTTPException(429, "请求过于频繁，请稍后再试", headers={"Retry-After": "60"})
        response = run_grounded(payload)
        return ChatResponse.model_validate({k: v for k, v in response.items() if k != "question"})

    @app.post("/api/knowledge", response_model=KnowledgeOut, status_code=201, dependencies=[Depends(require_admin)])
    def create_knowledge(payload: KnowledgeCreate, store_id: str = Query(default="store-demo", pattern=STORE_PATTERN)):
        ensure_no_pii(payload.title, payload.content, *payload.keywords)
        return get_db().create_knowledge(payload.model_dump(), store_scope(store_id))

    @app.get("/api/knowledge", response_model=list[KnowledgeOut])
    def list_knowledge(status: str | None = Query(default=None, pattern="^(draft|published)$"),
                       draft: bool | None = Query(default=None),
                       store_id: str = Query(default="store-demo", pattern=STORE_PATTERN)):
        if draft is True:
            status = "draft"
        return get_db().list_knowledge(store_scope(store_id), status)

    @app.patch("/api/knowledge/{knowledge_id}", response_model=KnowledgeOut, dependencies=[Depends(require_admin)])
    def update_knowledge(knowledge_id: str, payload: KnowledgeUpdate,
                         store_id: str = Query(default="store-demo", pattern=STORE_PATTERN)):
        ensure_no_pii(payload.title or "", payload.content or "", payload.change_note or "", *(payload.keywords or []))
        item = get_db().update_knowledge(knowledge_id, payload.model_dump(exclude_unset=True), store_scope(store_id))
        if not item:
            raise HTTPException(404, "知识条目不存在")
        return item

    @app.get("/api/knowledge/health")
    def knowledge_health(store_id: str = Query(default="store-demo", pattern=STORE_PATTERN)):
        return get_db().knowledge_health(store_scope(store_id))

    @app.post("/api/knowledge/publish", response_model=PublishResponse, dependencies=[Depends(require_admin)])
    def publish_knowledge(store_id: str = Query(default="store-demo", pattern=STORE_PATTERN)):
        store_id = store_scope(store_id)
        ensure_no_pii(*[f"{item['title']}\n{item['content']}\n{' '.join(item['keywords'])}" for item in get_db().list_knowledge(store_id, "draft")])
        try:
            return get_db().publish(store_id)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc

    @app.get("/api/knowledge/export", dependencies=[Depends(require_admin)])
    def export_knowledge(store_id: str = Query(default="store-demo", pattern=STORE_PATTERN)):
        database = get_db()
        store_id = store_scope(store_id)
        store = database.get_store(store_id)
        payload = {
            "store": {"id": store_id, "name": store["name"], "is_demo": bool(store["is_demo"])},
            "published_version": store["published_version"], "draft_version": store["draft_version"],
            "exported_at": now_iso(), "published": database.list_knowledge(store_id, "published"),
            "drafts": database.list_knowledge(store_id, "draft"),
            "disclaimer": "演示门店数据，仅用于产品功能演示，不代表真实商户。" if store["is_demo"] else "门店知识导出。",
        }
        return Response(content=json.dumps(payload, ensure_ascii=False, indent=2),
                        media_type="application/json; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{store_id}-knowledge.json"'})

    @app.get("/api/conversations", response_model=list[dict], dependencies=[Depends(require_admin)])
    def list_conversations(limit: int = Query(default=100, ge=1, le=500),
                           store_id: str = Query(default="store-demo", pattern=STORE_PATTERN)):
        return get_db().list_conversations(store_scope(store_id), limit)

    @app.get("/api/conversations/{conversation_id}", response_model=dict, dependencies=[Depends(require_admin)])
    def get_conversation(conversation_id: str, store_id: str = Query(default="store-demo", pattern=STORE_PATTERN)):
        item = get_db().get_conversation(conversation_id, store_scope(store_id))
        if not item:
            raise HTTPException(404, "会话记录不存在")
        return item

    @app.post("/api/conversations/{conversation_id}/correction", response_model=CorrectionOut, status_code=201, dependencies=[Depends(require_admin)])
    def create_correction(conversation_id: str, payload: CorrectionCreate,
                          store_id: str = Query(default="store-demo", pattern=STORE_PATTERN)):
        ensure_no_pii(payload.corrected_answer, payload.note or "")
        try:
            return get_db().create_correction(conversation_id, payload.corrected_answer, payload.note, store_scope(store_id))
        except KeyError as exc:
            raise HTTPException(404, "会话记录不存在") from exc

    @app.get("/api/corrections", response_model=list[CorrectionOut], dependencies=[Depends(require_admin)])
    def list_corrections(status: str | None = Query(default=None, pattern="^(pending|approved)$"),
                         store_id: str = Query(default="store-demo", pattern=STORE_PATTERN)):
        rows = get_db().list_corrections(store_scope(store_id))
        return [row for row in rows if not status or row["status"] == status]

    @app.post("/api/corrections/{correction_id}/approve", response_model=CorrectionOut, dependencies=[Depends(require_admin)])
    def approve_correction(correction_id: str, store_id: str = Query(default="store-demo", pattern=STORE_PATTERN)):
        try:
            return get_db().approve_correction(correction_id, store_scope(store_id))
        except KeyError as exc:
            raise HTTPException(404, "纠正记录不存在") from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.get("/api/business/template")
    def business_template():
        return Response(content=csv_template(), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": 'attachment; filename="dianda-business-template.csv"'})

    @app.post("/api/business/import", dependencies=[Depends(require_admin)])
    async def business_import(store_id: str = Query(default="store-demo", pattern=STORE_PATTERN),
                              file: UploadFile = File(...)):
        store_id = store_scope(store_id)
        data = await file.read(2 * 1024 * 1024 + 1)
        try:
            rows = parse_business_csv(data)
            count = get_db().import_business_rows(store_id, rows)
        except BusinessImportError as exc:
            raise HTTPException(422, {"message": "CSV 校验失败，未写入任何记录", "errors": exc.errors}) from exc
        return {"store_id": store_id, "imported_rows": count, "source": "imported",
                "message": "全部校验通过并写入；同门店同日期同单品覆盖，不重复计数。"}

    @app.get("/api/business/insights", dependencies=[Depends(require_admin)])
    def get_business_insights(store_id: str = Query(default="store-demo", pattern=STORE_PATTERN),
                              question: str = Query(default="经营情况怎么样？", min_length=1, max_length=1000)):
        database = get_db()
        store_id = store_scope(store_id)
        return business_insights(database.get_store(store_id), database.business_metrics(store_id),
                                 database.business_reviews(store_id), question.strip())

    @app.get("/api/brief", dependencies=[Depends(require_admin)])
    def brief(store_id: str = Query(default="store-demo", pattern=STORE_PATTERN)):
        database = get_db()
        store_id = store_scope(store_id)
        store = database.get_store(store_id)
        conversations = database.list_conversations(store_id, 500)
        categories: dict[str, int] = {}
        for row in conversations:
            for citation in row["citations"]:
                categories[citation["category"]] = categories.get(citation["category"], 0) + 1
        top_questions = [{"category": category, "count": count} for category, count in sorted(categories.items(), key=lambda pair: (-pair[1], pair[0]))[:5]]
        if not top_questions:
            top_questions = [{"category": "暂无记录", "count": 0}]
        metrics = database.business_metrics(store_id)
        source = "imported" if metrics else "demo"
        if metrics:
            business = {"record_count": len(metrics), "orders": sum(row["orders"] for row in metrics),
                        "revenue": round(sum(float(row["revenue"]) for row in metrics), 2)}
            dates = sorted({row["date"] for row in metrics})
            period = f"{dates[0]} 至 {dates[-1]}（导入记录）"
            title = f"{store['name']}晨间经营简报"
            data_source = "管理员导入的 CSV 经营记录（真实导入，非演示经营数据）"
            action_items = ["查看低评分评价与订单靠后单品，结合人工判断决定是否调整。", "补齐缺失日期与单品记录后再比较趋势。", "本简报不预测利润或承诺营收提升。"]
            disclaimer = "营收与订单来自商家导入，未经独立核验；会话统计来自本地问答记录，二者不得混为商家真实效果。"
        else:
            business = {"record_count": 0}
            period = "当前测试周期"
            title = f"{store['name']}晨间经营简报（演示）"
            data_source = "演示门店与本地测试会话；没有导入经营数据，不是真实经营数据"
            action_items = ["查看待处理纠正，确认后发布新知识版本。", "为无依据和高风险转人工问题补充门店资料。", "上传经营 CSV 后，本简报将优先使用导入记录。"]
            disclaimer = "统计仅来自本机演示/测试会话，不代表营收、客流或真实商家效果。"
        return {"title": title, "is_demo": source == "demo", "data_source": data_source, "source": source,
                "period": period, "metrics": {**database.stats(store_id), **business}, "top_questions": top_questions,
                "action_items": action_items, "disclaimer": disclaimer}

    @app.get("/api/stats", dependencies=[Depends(require_admin)])
    def stats(store_id: str = Query(default="store-demo", pattern=STORE_PATTERN)):
        store_id = store_scope(store_id)
        return {**get_db().stats(store_id), "is_demo": get_db().get_store(store_id)["is_demo"]}

    @app.post("/api/impact/estimate")
    def impact_estimate(payload: ImpactEstimateRequest):
        total_questions = payload.period_days * payload.daily_questions
        automated = total_questions * payload.automation_rate
        hours = automated * payload.seconds_per_question / 3600
        return {
            "period_days": payload.period_days, "daily_questions": payload.daily_questions,
            "seconds_per_question": payload.seconds_per_question, "automation_rate": payload.automation_rate,
            "total_questions": total_questions, "automated_questions": automated,
            "estimated_seconds_saved": hours * 3600, "estimated_hours_saved": round(hours, 4),
            "estimated_workdays_saved": round(hours / 8, 4),
            "formula": "hours_saved = period_days × daily_questions × automation_rate × seconds_per_question ÷ 3600",
            "assumptions": [
                "period_days 为实际营业天数；daily_questions 为该门店人工接待问题量。",
                "automation_rate 为可完全由系统回答的比例；转人工、复核和纠正时间未扣除。",
                "seconds_per_question 为一次人工回答的平均耗时，不是系统响应时间。",
                "估算按 8 小时/工作日换算；不包含培训、维护、导入与审核成本。",
                "不衡量回答质量、收入变化或客户满意度；automation_rate=0 时节省为 0。",
            ],
            "notice": "estimate not guarantee：这是可编辑假设下的测算，不是已实现收益或对商家的承诺。",
        }

    @app.get("/api/privacy")
    def privacy():
        return {
            "title": "店答隐私与数据说明", "is_demo": True,
            "data_stored": ["门店ID", "会话ID", "顾客提问原文", "回答与引用", "店主纠正内容", "管理员导入的经营CSV记录"],
            "purpose": "用于可追溯问答、人工纠正、知识治理与经营统计。",
            "retention": "数据保存在本服务 SQLite 中，不设自动保留期限；调用删除接口后立即清除该门店会话。",
            "deletion": "DELETE /api/data/{session_id}?store_id= 删除指定门店的会话、关联纠正及未发布来源草稿。",
            "published_content": "已发布知识按历史版本保留，解除会话删除来源引用；请勿把个人信息写入可发布知识。",
            "session_credential": "session_id 是不可猜测的 UUID，也是删除该门店会话数据的能力凭证。",
            "store_isolation": "知识、会话、纠正、简报、经营数据与统计均按 store_id 隔离；默认 store-demo。",
            "external_model": {
                "enabled": settings.live_enabled and not settings.force_demo,
                "description": ("配置完整时，问题和当前门店已发布知识片段会发送至 OPENAI_BASE_URL 指向的兼容服务。" if settings.live_enabled and not settings.force_demo else "当前未配置真实模型，不向外部模型服务发送数据。"),
                "variables": ["OPENAI_API_KEY", "OPENAI_BASE_URL", "OPENAI_MODEL"],
            },
            "commitments": ["只使用当前门店已发布、未过期、无冲突知识作为事实来源。", "高风险或无依据问题转人工。",
                            "store-demo 与 store-b 均为演示门店，不代表真实商户。", "经营导入数据与演示数据明确区分，节省时间为测算而非承诺。"],
        }

    @app.delete("/api/data/{session_id}")
    def delete_session_data(session_id: str, store_id: str = Query(default="store-demo", pattern=STORE_PATTERN)):
        deleted = get_db().delete_session(session_id, store_scope(store_id))
        return {"deleted": True, "store_id": store_id, "session_id": session_id, "deleted_conversations": deleted}

    return app


app = create_app()
