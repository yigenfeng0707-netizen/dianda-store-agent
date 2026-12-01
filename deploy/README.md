# 店答公网部署

## 方式一：临时隧道（最快，关闭电脑后失效）

1. 启动后端：`cd backend && ./start.sh`
2. 启动前端：`cd frontend && npm run dev`
3. 使用临时隧道工具将前端5173端口映射到公网HTTPS。
4. 评审期间保持电脑和两个进程运行。

该方式适合首轮快速提交，不适合年度长期经营。

## 方式二：云服务器（稳定，推荐年度经营）

前置条件：

- 一台可访问公网的Linux服务器；
- 一个域名，DNS A记录指向服务器；
- 服务器开放80/443端口；
- Docker与Docker Compose。

步骤：

1. 将项目复制到服务器。
2. 复制静态构建产物：

   ```bash
   cd frontend
   npm ci
   npm run build
   rm -rf ../deploy/frontend
   mkdir -p ../deploy/frontend
   cp -R dist/. ../deploy/frontend/
   ```

3. 在`deploy/.env`中填写：

   ```text
   SITE_DOMAIN=dianda.example.com
   ACME_EMAIL=you@example.com
   DIANDA_FORCE_DEMO=1
   DIANDA_ADMIN_TOKEN=replace-with-a-long-random-token
   DIANDA_PUBLIC_DOCS=0
   ```

4. 启动：

   ```bash
   cd deploy
   docker compose up -d --build
   ```

5. 检查：

   ```bash
   curl https://dianda.example.com/api/health
   curl -I https://dianda.example.com/
   ```

6. 在工作台“隐私与数据”页面输入管理员令牌后，才能查看会话、纠正、统计和修改知识。令牌只保存在当前浏览器sessionStorage，不写入URL。
7. 配置真实模型前，先确认隐私政策和数据发送范围；将`DIANDA_FORCE_DEMO`改为`0`并填写模型变量后重启backend。
8. 公网必须设置高熵`DIANDA_ADMIN_TOKEN`；生产环境保持`DIANDA_PUBLIC_DOCS=0`关闭接口文档。

## 数据与备份

- SQLite保存在Docker卷`backend_data`的`/data/dianda.db`。
- 每日备份数据库卷，备份文件加密存储。
- 域名、证书卷和数据卷均需保留；删除卷会永久删除数据。

## 安全

- 默认强制演示引擎，不发送数据到外部模型。
- Caddy自动申请和续期HTTPS证书。
- 公网部署前建议增加后台访问控制、速率限制和请求体大小限制。
- 不要把`.env`、数据库或真实用户会话提交到代码仓库。
