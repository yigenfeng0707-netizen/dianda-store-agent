# 店答 DianDa

面向餐饮小商户的可信顾客问答与经营分析智能体。门店知识库是问答的事实来源：回答附带引用，未知或高风险问题转人工，店主纠正经批准并发布后才进入问答。

参赛方向：支付宝智能体涌现奖·消费新体验。

**在线应用（ECS实时后端）：** https://dianda.opcopcos.cn/

**在线静态演示：** https://yigenfeng0707-netizen.github.io/dianda-store-agent/

在线应用使用明确标识的演示门店和演示数据，默认确定性演示引擎；静态演示包的问答与经营数据仅在本机模拟，不冒充实时后端或真实商户数据。

V2支持多门店隔离、Agent能力发现与机器问答、CSV经营数据导入、自然语言经营分析、知识有效期与冲突治理、评审任务引导和透明时间节省测算。演示商户、演示数据、确定性引擎和真实用户研究边界均在界面与材料中明确标识。

## 已实现

- 门店知识导入、草稿与发布版本；
- 自然语言问答、引用追溯、未知/高风险转人工；
- 店主纠正、批准为知识草稿；
- 会话记录与删除；
- 明确标注的演示经营简报；
- 默认确定性演示引擎；可选OpenAI兼容真实模型；
- 公网URL部署结构、独立静态演示包、Skill包；
- 可选管理员令牌保护知识写入、会话、纠正、统计与导出；
- 未知实体、日期限定与高风险问题转人工，限流与敏感信息发布检查。

## 一键启动（Docker Compose）

```bash
cp deploy/.env.example deploy/.env
# 填写 SITE_DOMAIN、ACME_EMAIL 和 DIANDA_ADMIN_TOKEN
cd deploy
docker compose up -d --build
```

Caddy将`/api`代理到FastAPI；默认仅发布本机8080端口，由现有NPM/OpenResty提供公网HTTPS。生产环境默认关闭接口文档。未配置真实模型时使用确定性演示引擎。

## 本地启动

### 后端

```bash
cd backend
uv sync
./start.sh
```

默认：`http://127.0.0.1:8000`，接口文档：`http://127.0.0.1:8000/docs`。

### 前端

```bash
cd frontend
npm install
npm run dev
```

默认：`http://127.0.0.1:5173`。开发服务器将`/api`代理到8000端口。

### 真实模型（可选）

复制`backend/.env.example`为`backend/.env`，配置：

```text
OPENAI_API_KEY=...
OPENAI_BASE_URL=https://your-compatible-service/v1
OPENAI_MODEL=your-model
```

未完整配置时始终使用演示引擎。真实模型输出仍须通过结构、引用归属和知识原文校验；失败时明确降级，不生成无依据回答。

## 测试

```bash
cd backend
uv run pytest -q

cd ../frontend
npm run build
npm run build:static
```

## 参赛包

- `submission/dianda-static.zip`：官方允许的静态网页产物；
- `submission/dianda-skill.zip`：可选Skill包；
- `submission/作品提交说明.md`：作品信息、使用说明、模型与数据来源、真实边界；
- `submission/media/`：封面、产品截图和演示视频。

静态包在无后端环境中明确显示“静态演示包·非实时模型/非真实经营数据”，不会伪装成在线服务。

## 文档

- `docs/00-赛规与评分基线.md`：官方规则、六维评审、提交要求、截止冲突处理；
- `docs/01-五日冲刺MVP范围冻结.md`：P0/P1/P2、接口契约和验收标准；
- `docs/02-测试与证据台账.md`：已执行测试、修复记录和待补证据。

## 真实性与安全边界

- “巷里小馆”是演示商户，不是真实客户；
- 经营简报来自演示/测试会话，不代表真实营收或客流；
- 当前无真实付费客户，不宣称收益提升；
- 不自动承诺价格、库存、优惠、配送、赔偿、过敏或食品安全结论；
- 配置外部模型时，问题和检索到的已发布知识片段会发送到所配置的兼容服务；隐私页面会显示当前状态。
