# 店答 ECS 部署与 CI/CD

## 1. 架构

```text
GitHub main 推送
  → GitHub Actions：后端测试、前端在线构建、依赖审计
  → 生成公开 Release：dianda-release.tar.gz + SHA256SUMS
  → ECS systemd timer 每5分钟检查最新 Release
  → 校验 SHA256 → SQLite 在线备份 → 切换 release
  → Docker Compose：Caddy（本机8080）+ FastAPI + SQLite 持久卷
  → 现有 NPM/OpenResty（公网443）反向代理到 Caddy
  → 后端与 Caddy 健康检查，失败自动回滚
```

目标域名：`dianda.opcopcos.cn`
ECS公网IP：`47.98.35.86`
地域：华东1（杭州）
实例：`i-bp18jcclzbwf9jw9jx95`

线上应用：https://dianda.opcopcos.cn/ （HTTPS已签发，HTTP自动跳转）

GitHub Pages静态演示保留为兜底：
https://yigenfeng0707-netizen.github.io/dianda-store-agent/

## 2. 安全边界

- `DIANDA_ADMIN_TOKEN`只写入ECS的`/opt/dianda/.env`，权限600；
- `.env`、数据库、备份和密钥不进入Git仓库或Release；
- 前端在线构建不得设置`VITE_ADMIN_TOKEN`；
- 生产环境`DIANDA_PUBLIC_DOCS=0`，关闭接口文档；
- 默认`DIANDA_FORCE_DEMO=1`，不发送数据到外部模型；
- 公网只开放80/443，不开放8000或8080；8080发布在ECS网卡但仅供现有边缘代理经私网访问；
- Cloud Shell仅用于首次初始化，不保存长期凭证。

## 3. 首次初始化

先确认现有边缘服务和店答拟使用的本机端口：

```bash
sudo ss -lntp | grep -E ':(80|443|8080)\b' || true
sudo docker ps --format '{{.Names}} {{.Ports}}'
```

当前80/443已由NPM/OpenResty提供，其中`npm.opcopcos.cn`可正常返回401登录页。店答默认让Caddy只发布本机8080端口，不申请证书、不接管公网80/443。现有NPM继续负责`dianda.opcopcos.cn`的TLS证书和反向代理。NPM运行在Docker容器中时，目标应填ECS私网IP`http://172.29.135.71:8080`，不要填容器自己的`127.0.0.1`。

请勿停止现有OpenResty/NPM，也不要删除或修改其他域名的解析记录。

推荐在ECS控制台的「远程连接」中打开内嵌Cloud Shell/终端，执行一条引导命令（自动下载、校验最新Release，并完成初始化）。不要使用独立的临时Cloud Shell虚拟机，脚本会校验ECS私网IP并拒绝错误主机：

```bash
sudo -E bash -c 'export GITHUB_REPO=yigenfeng0707-netizen/dianda-store-agent SITE_DOMAIN=dianda.opcopcos.cn CADDY_HTTP_PORT=8080; curl -fsSL https://raw.githubusercontent.com/yigenfeng0707-netizen/dianda-store-agent/main/scripts/ecs/bootstrap-cloud-shell.sh | bash'
```

也可将发布包中的`install-agent.sh`、`deploy-agent.sh`、`backup_sqlite.py`放在同一目录，然后以root执行：

```bash
export GITHUB_REPO=yigenfeng0707-netizen/dianda-store-agent
export SITE_DOMAIN=dianda.opcopcos.cn
export CADDY_HTTP_PORT=8080
export DIANDA_ADMIN_TOKEN="$(openssl rand -hex 32)"
sudo -E bash install-agent.sh
```

初始化会：

- 创建`deploy`系统用户；
- 创建`/opt/dianda/{releases,backups/database,scripts/ecs}`；
- 创建权限600的`.env`；
- 安装`dianda-deploy.service`和每5分钟运行的timer；
- 保留已有`.env`，不会覆盖。

首次手动部署：

```bash
sudo systemctl start dianda-deploy.service
sudo systemctl status dianda-deploy.service --no-pager
sudo tail -n 100 /opt/dianda/deploy.log
```

## 4. DNS与HTTPS

在阿里云DNS中新增：

```text
主机记录：dianda
记录类型：A
记录值：47.98.35.86
TTL：600
```

确认解析生效：

```bash
dig +short dianda.opcopcos.cn
```

公网TLS证书由现有NPM/OpenResty申请和续期，Caddy通过本机HTTP端口接收代理流量。ECS安全组保留TCP 80和443，不开放8000或8080。

## 5. CI/CD发布

工作流：`.github/workflows/deploy-ecs.yml`

触发方式：

- 推送`main`；
- GitHub仓库页面手动执行`Deploy release`。

发布步骤：

1. Python 3.12运行后端测试；
2. Node 22执行`npm ci`、`npm run build`、`npm run test:demo`、`npm audit --omit=dev`；
3. 生成扁平布局部署包；
4. 校验压缩包、SHA256、Compose和前端资源；
5. 创建公开Release；
6. ECS代理在5分钟内拉取并部署。

Release附件固定为：

- `dianda-release.tar.gz`
- `SHA256SUMS`
- `release.json`

## 6. 健康检查

```bash
curl -fsS https://dianda.opcopcos.cn/api/health
curl -I https://dianda.opcopcos.cn/
```

预期：

- 首页200；
- `/api/health`返回`dianda-backend`；
- 部署代理同时检查后端容器API、Caddy运行状态和经Caddy的`/api/health`；
- `/docs`、`/redoc`、`/openapi.json`返回404；
- 无令牌访问`/api/brief`返回401；
- 正确令牌可访问管理接口。

功能烟测：

- 已知问题返回引用；
- 未知菜品转人工；
- 多门店数据隔离；
- CSV模板下载和导入；
- 经营分析只基于导入数据；
- 会话删除生效。

## 7. 备份与回滚

数据库位于Docker卷`dianda_backend_data`。部署代理在切换版本前，通过SQLite在线备份API生成一致性备份，保留最近10份：

```text
/opt/dianda/backups/database/
```

健康检查失败时：

1. 停止新版本；
2. 恢复`current`软链接到上一release；
3. 重新构建并启动上一版本；
4. 再次执行健康检查。

普通回滚只回滚应用和前端，不自动回滚数据库。数据库迁移必须保持向后兼容。

## 8. 常见问题

### 80端口被占用

不要直接停止未知服务。先确认站点和容器：

```bash
sudo ss -lntp | grep ':80\b'
sudo docker ps --format '{{.Names}} {{.Ports}}'
```

默认已避开端口冲突：Caddy只发布本机8080，由现有NPM/OpenResty代理。不要停止未知服务；若8080也被占用，先检查归属，再通过`CADDY_HTTP_PORT`选择其他本机端口。

### Release下载失败

检查ECS能否访问GitHub：

```bash
curl -I https://github.com/
curl -I https://api.github.com/repos/yigenfeng0707-netizen/dianda-store-agent/releases/latest
```

### 部署无反应

```bash
sudo systemctl start dianda-deploy.service
sudo journalctl -u dianda-deploy.service -n 100 --no-pager
sudo tail -n 100 /opt/dianda/deploy.log
```

### 管理员令牌丢失

不要从日志或聊天中找回。编辑`/opt/dianda/.env`，生成新的高熵令牌并重启backend。令牌只保存在服务器和当前浏览器sessionStorage中。
