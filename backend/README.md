# 店答 DianDa Backend

“店答”是消费新体验赛道的小店知识问答原型。后端只根据**当前已发布知识快照**回答；事实回答带引用，未知或高风险问题转人工，店主纠正经批准并发布后才会影响问答。

当前数据为演示门店“巷里小馆”，不是真实商户或真实经营数据。默认不调用任何外部模型，响应与健康检查明确返回 `mode: "demo"`。

## 公网安全配置

公网部署前必须配置随机管理员令牌，并关闭公开 API 文档：

```bash
export DIANDA_ADMIN_TOKEN="$(openssl rand -hex 32)"
export DIANDA_PUBLIC_DOCS=false
# 仅当前端跨域时才需要：
# export DIANDA_CORS_ORIGINS="https://your-frontend.example"
./start.sh
```

`DIANDA_ADMIN_TOKEN` 为空时保留本地现有行为；配置后，下列管理接口要求请求头 `X-Admin-Token` 精确匹配，缺失或错误均返回 `401`：

- 知识新增、修改、发布、导出；
- 会话列表与详情；
- 纠正列表、创建、批准；
- `/api/brief`、`/api/stats`。

令牌使用 `secrets.compare_digest` 比较。`GET /api/store`、`GET /api/health`、`GET /api/privacy`、`POST /api/chat`、`DELETE /api/data/{session_id}` 保持公开；`GET /api/knowledge` 维持原有行为。CORS 默认仅本地 5173，允许 `X-Admin-Token`；公网同源反向代理无需额外 CORS 配置。

管理员请求示例：

```bash
curl -s http://127.0.0.1:8000/api/brief \
  -H "X-Admin-Token: $DIANDA_ADMIN_TOKEN"
```

### 会话能力凭证与隐私

`POST /api/chat` 的 `session_id` 必须为不可猜测 UUID；服务端自动生成时满足该要求。**UUID 等同删除该会话数据的能力凭证**，应妥善保管，不能公开分享。删除接口按需求保持公开，但调用者必须知道完整 UUID。删除时会清除会话、关联纠正及由它们生成的未发布知识草稿；已发布知识仍按线上/历史版本保留，并解除对已删除会话/纠正的来源引用。

### 限流与文档

- 每 `session_id` 每分钟最多 20 次 chat，每来源 IP 每分钟最多 60 次，超限返回 `429` 和 `Retry-After: 60`。内存计数仅供单进程使用，多进程部署应在网关汇总限流。
- `DIANDA_PUBLIC_DOCS=false` 关闭 `/docs`、`/redoc`、`/openapi.json`。代码默认开启以便本地调试，公网必须显式关闭。
- 发布知识前扫描手机号、身份证号、邮箱；命中时拒绝保存/发布并提示脱敏，不自动改写。
- 静态知识不承诺“今天/明天/现在”等当日状态；未知具体菜品或服务实体直接转人工。

## 环境与启动

要求 Python 3.12+（已在 Python 3.14.5 验证）和 `uv`。

```bash
cd backend
cp .env.example .env          # 可选；默认无密钥
./start.sh
```

默认监听 `0.0.0.0:8000`。可设置 `HOST=127.0.0.1 PORT=8000 ./start.sh`。

等价手动命令：

```bash
cd backend
uv sync
uv run uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

- API 文档：<http://127.0.0.1:8000/docs>
- 健康检查：<http://127.0.0.1:8000/api/health>
- SQLite：默认 `backend/data/dianda.db`，可用 `DIANDA_DB_PATH` 修改。
- CORS：允许 `http://localhost:5173`、`http://127.0.0.1:5173` 和本地同源端口；不开放任意外部 Origin。
- 不自动加载 `.env`；请按 shell 语法 `export` 所需变量，或使用 `uv run --env-file .env ...`。

## 演示引擎

结构化检索按类目意图、同义词/关键词、中文二元文本相关度打分；只拼接已发布条目原文，不自由生成事实。

演示门店知识包括：

- 宫保鸡丁 38 元、番茄炒蛋 22 元、米饭 3 元；
- 每日 11:00—22:00 营业；
- 配送 3 公里、20 元起送、配送费 3 元；
- 公共停车区域、电话预订、协助开票；
- 不放辣、过敏、赔偿、食品安全、医疗等事项转人工。

示例：

```bash
curl -s http://127.0.0.1:8000/api/chat \
  -H 'Content-Type: application/json' \
  -d '{"message":"你们几点关门？"}'
```

## 可选真实模型

同时配置以下三项后，`/api/health` 的 `mode` 变为 `live`：

```bash
export OPENAI_API_KEY='你的密钥'
export OPENAI_BASE_URL='https://你的兼容服务/v1'
export OPENAI_MODEL='你的模型名'
./start.sh
```

使用 OpenAI 兼容 `POST /chat/completions`，只发送问题与检索到的已发布知识片段。真实输出必须满足：

1. JSON 结构严格校验：仅允许 `answer`、`citation_ids`、`needs_human`；
2. 引用必须属于本次检索结果和已发布知识；
3. 回答须逐字包含引用原文，禁止引入材料外数字、保证词或高风险承诺；
4. 请求异常、超时、JSON/引用/业务复核失败均降级为确定性演示引擎，响应 `mode: "demo"`、`fallback: true`，并给出不含请求内容的失败原因。

`DIANDA_FORCE_DEMO=true` 可强制演示。密钥不会写入仓库或日志。部署真实服务前请自备认证和访问控制；本 MVP 是单门店原型，不包含店主登录、支付或自动退款。

## API 契约

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/health` | 状态、版本、`demo/live` 模式 |
| GET | `/api/store` | 演示门店与发布/草稿版本 |
| GET | `/api/knowledge?status=draft` | 知识列表；`?draft=true` 等价于 `status=draft` |
| POST | `/api/knowledge` | 新增知识草稿 |
| PATCH | `/api/knowledge/{id}` | 修改草稿；修改已发布条目生成替代草稿 |
| POST | `/api/knowledge/publish` | 原子发布完整知识快照，保留历史版本 |
| GET | `/api/knowledge/export` | 导出已发布知识与草稿 JSON |
| POST | `/api/chat` | grounded 问答并保存会话 |
| GET | `/api/conversations` | 会话与回答列表 |
| GET | `/api/conversations/{id}` | 单条会话 |
| POST | `/api/conversations/{id}/correction` | 保存店主纠正 |
| GET | `/api/corrections?status=pending` | 纠正列表 |
| POST | `/api/corrections/{id}/approve` | 批准为知识草稿（幂等） |
| GET | `/api/brief` | `is_demo: true` 的演示经营简报 |
| GET | `/api/stats` | 本地测试统计，`is_demo: true` |
| GET | `/api/privacy` | 隐私、外部模型与删除说明 |
| DELETE | `/api/data/{session_id}` | 删除会话及关联纠正 |

`POST /api/chat` 响应字段：

```json
{
  "id": "a-...",
  "session_id": "demo-session",
  "answer": "根据门店已发布资料：\n巷里小馆每日11:00—22:00营业，22:00停止接单。",
  "status": "answered",
  "citations": [{"id": "k-...", "title": "营业时间", "snippet": "...", "category": "hours", "version": 2}],
  "needs_human": false,
  "mode": "demo",
  "engine": "deterministic-demo-v1",
  "fallback": false,
  "fallback_reason": null,
  "created_at": "2026-12-01T00:00:00.000+00:00"
}
```

`status` 枚举：`answered`、`needs_human`、`blocked`、`error`。

## 测试

```bash
cd backend
uv sync
uv run pytest
```

测试使用临时 SQLite 和本地模拟响应，不访问外部付费 API。覆盖标准问答、引用、多事实、无依据转人工、未知实体、日期限定、动态信息、高风险拦截、纠正批准与发布、草稿隔离、知识替换与旧知识保留、导出、删除及来源草稿清理、旧库迁移、PII、隐私、管理员鉴权、CORS、文档开关、限流、简报演示标识、模式标识、中文分类、模型失败/幻觉/跨实体降级。

已污染的开发库不能代表干净演示状态。重置时请先停止服务并备份需要保留的数据，然后删除 `backend/data/dianda.db`（以及 `-wal`、`-shm`）后重启；启动会自动重新生成 12 条演示知识。测试夹具始终使用临时数据库，不需要重置用户数据。
