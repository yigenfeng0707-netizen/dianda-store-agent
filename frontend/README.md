# 店答 DianDa Frontend

店答——小店顾客问答与晨间经营简报智能体的 React + TypeScript + Vite 前端。

## 功能

- 首页与演示导航
- 顾客问答：欢迎语、建议问题、消息气泡、知识引用、转人工提示、确定性演示/真实模型标识、session localStorage 持久化
- 店主工作台：知识分类列表、新增与编辑草稿、发布版本、知识导出、纠正审批、顾客会话纠正、晨间简报演示水印、隐私说明与会话删除
- 加载、错误、空状态与重试
- 响应式墨绿 / 米白 / 暖金界面

## 本地开发

要求 Node.js 18+。

```bash
npm install
cp .env.example .env
npm run dev
```

开发服务器默认 `http://localhost:5173`，`/api` 代理到 `http://127.0.0.1:8000`。修改地址可在 `.env` 中设置 `VITE_API_BASE_URL`。

后端启动后，页面优先请求真实接口。健康检查用于识别在线服务；问答模式以每条响应的 `mode` 字段为准。

## 生产构建与静态托管

在线版：

```bash
npm run build
```

将 `dist/` 全部内容交给任意静态服务器。资源使用相对路径，路由使用 HashRouter，不依赖后端专用页面路由；仅 `/api` 需要同源反向代理到后端 8000 端口。

静态演示包：

```bash
npm run build:static
```

该命令使用 `.env.static`（`VITE_STATIC_DEMO=true`）。将 `dist/` 根目录内容打包为 ZIP 即可评审，不需要安装依赖或执行构建。`file://` 直接打开 `dist/index.html` 也会进入本地演示模式。

演示模式行为：

1. 仍先尝试健康检查，优先使用在线后端。
2. API 不可达时启用内置的少量确定性门店知识、回答与经营简报。
3. 页面显著显示“静态演示包 · 非实时模型 · 非真实经营数据”，不会显示伪造的真实模型模式。
4. 演示中的新增、编辑、发布、纠正批准和删除仅作用于浏览器 localStorage，不会上传。
5. 不使用远程字体或图片，离线也能保持完整布局。

> 当前 `dist/` 为最后一次 `npm run build:static` 的输出，可直接用于静态演示 ZIP。公网在线部署请重新执行 `npm run build`。

## 接口

`src/lib/api.ts` 封装以下契约：

- `GET /api/health`
- `GET /api/store`
- `GET /api/knowledge`（草稿查询使用 `status=draft`）
- `POST /api/knowledge`
- `PATCH /api/knowledge/{id}`
- `POST /api/knowledge/publish`
- `GET /api/knowledge/export`
- `POST /api/chat`
- `GET /api/conversations`
- `POST /api/conversations/{id}/correction`
- `GET /api/corrections`
- `POST /api/corrections/{id}/approve`
- `GET /api/brief`
- `GET /api/privacy`
- `DELETE /api/data/{session_id}`

## 管理员令牌

在 `.env` 配置 `VITE_ADMIN_TOKEN` 后，管理接口会自动携带 `X-Admin-Token`。评审也可在店主工作台“隐私与数据”页输入令牌，令牌仅保存于当前标签页的 `sessionStorage`，不写入 URL、不打印或回显。

公开接口 `/api/health`、`/api/store`、`/api/privacy`、`/api/chat` 与 `DELETE /api/data/{session_id}` 不附加令牌。静态演示包无需令牌。

## 验证记录

- `npm install`：通过
- `npm run build`：TypeScript 与 Vite 生产构建通过
- `npm run build:static`：清空 dist 后静态演示生产构建通过
- `npm audit --omit=dev --registry=https://registry.npmjs.org`：0 vulnerabilities（react-router-dom 7.18.7）
- `npm run test:demo`：17 项静态问答护栏断言通过（时间限定、未知菜品、未知服务、通用价格询问、已知实体与配送规则）
- 浏览器验证：首页、顾客问答（引用与转人工）、知识库列表、新增知识弹窗、晨间简报水印、隐私与删除界面、390px 移动端布局

后端联调状态取决于后端服务是否在约定端口启动；未启动时在线版显示连接失败，静态包明确回退到本地演示。
