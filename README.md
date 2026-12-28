# 路享 Go · Luxiango

公共交通聊天助手：uni-app 小程序 / H5 发送消息，Spring Boot 提供 API 与 SSE 转发，Python Agent 使用 LangChain / LangGraph 调用交通与地图服务并生成回复。MySQL 保存账号、会话和用量，Redis 保存登录态、会话锁、确认数据和用量快照。

## 当前功能

### 聊天与路线

- 支持当前出发的同城公交、地铁路线规划，以及城市、线路、站点、地点搜索。
- 支持推荐、少换乘、少步行和按耗时排序的路线偏好。
- 腾讯地图为可选规划兜底：主交通无覆盖、缺少地点、无路线或异常时自动尝试；返回路线卡片，H5 可打开地图路线，微信小程序可查看目的地和复制链接。
- 支持路线回复的独立检查子 Agent，未通过检查的路线不会作为可行方案发布。
- 助手回复按 Markdown 渲染，流式输出，支持代码块复制、链接打开和失败重试。
- 支持附近站点、线路详情与最近来车预测；首末班和票价仅展示本次线路详情返回的数据。
- 附近查询支持授权定位和城市地点输入；定位失败可手填。未来班次、跨城规划和逐班时刻表暂不支持。

### 人机交互

- 不假定用户所在城市；城市、起点、终点、同名地点等必要信息缺失时，通过 `request_human_input` 卡片追问。
- 城市字段由用户输入城市名；同名地点、地址等真实候选优先提供单选或多选，而不是让用户填空。
- 卡片支持分步填写、上一步 / 下一步、取消、条件字段和进度显示；提交后恢复原规划流程。
- 城市、起终点、路线偏好等信息由 Agent 根据上下文和真实候选生成，不依赖固定表单模板。

### 管理后台与账号

- H5 和微信小程序首页可直接浏览，发送消息、发起查询或查看个人数据时需要登录；支持 H5 扫码登录、小程序确认登录、用户名密码登录和账号绑定。发送前登录会返回原首页并保留输入内容。
- 管理后台支持 RBAC、管理员 / 角色 / 菜单权限、用户、会话、字典、日志、在线会话管理。
- 会话详情按轮次展示对话、路线、确认卡片和工具调用日志；工具日志包含工具名、状态、错误码、耗时、参数和结果摘要。
- “系统概览”展示请求量、成功率、Token、工具执行次数和腾讯地图 API 调用次数。
- “服务状态”展示后端、MySQL、Redis、Agent、车来了、微信登录及腾讯地图各端点的最近调用状态。
- “服务管理”支持工具启停、选择优先级、工具与规划提示词编辑、地图自动兜底开关及恢复默认，保存后从下一次请求生效。
- 用量统计通过中间件回传并写入请求记录，不向控制台打印用量或工具日志。

## 环境要求

- Node.js 22、npm
- JDK 21、Maven 3.9
- Python 3.12、uv
- MySQL 8、Redis
- 微信小程序开发者工具（仅验证小程序时需要）

## 本地启动

### 1. 安装依赖

在仓库根目录执行：

```powershell
uv sync --project agents --locked
mvn -f backend/pom.xml package
npm --prefix app/miniapp ci --ignore-scripts
npm --prefix app/admin ci --ignore-scripts
```

### 2. 准备配置

复制配置模板：

```powershell
Copy-Item agents/.env.example agents/.env
Copy-Item backend/.env.example backend/.env
Copy-Item app/miniapp/.env.example app/miniapp/.env
```

创建 MySQL 数据库：

```sql
CREATE DATABASE IF NOT EXISTS luxiango CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
```

按需填写以下配置：

- `backend/.env`：`MYSQL_URL`、`MYSQL_USER`、`MYSQL_PASSWORD`、`REDIS_*`、`AGENT_BASE_URL`、`AGENT_API_TOKEN`、首次管理员 `ADMIN_BOOTSTRAP_USERNAME` / `ADMIN_BOOTSTRAP_PASSWORD`；本地 HTTP 设置 `COOKIE_SECURE=false`。
- `agents/.env`：`MODEL_API_KEY`、`MODEL_BASE_URL`、`MODEL_NAME`、`AGENT_API_TOKEN`、`REDIS_*`。
- `app/miniapp/.env`：`VITE_API_BASE_URL` 填后端根地址；留空时开发连接本机 8080。H5 开发通过 Vite 同源代理访问该地址；微信小程序直接请求该地址。仅覆盖 H5 开发代理时可设置 `MINIAPP_API_PROXY_TARGET`。
- 微信扫码登录：配置 `WECHAT_APP_ID`、`WECHAT_APP_SECRET`，并确保小程序包含确认页。

后端与 Agent 的 `AGENT_API_TOKEN` 必须一致；使用同一个 Redis 时，`REDIS_DATABASE` 和 `REDIS_NAMESPACE` 也必须一致。

腾讯地图默认关闭。需要时在 `agents/.env` 设置：

```dotenv
TENCENT_MAP_ENABLED=true
TENCENT_MAP_KEY=填写服务端 WebService Key
TENCENT_MAP_TIMEOUT_SECONDS=8
TENCENT_MAP_BUDGET_SECONDS=20
```

地图 Key 只放在 Agent 服务端，不能写入 H5、小程序或管理端配置。

车来了能力已内置到 Agent，无需安装、配置或启动独立交通服务。

### 3. 启动服务

分别在独立终端执行：

```powershell
.\scripts\dev.ps1 agents
.\scripts\dev.ps1 backend
.\scripts\dev.ps1 miniapp
.\scripts\dev.ps1 admin
```

| 服务 | 地址 | 健康检查 |
| --- | --- | --- |
| 后端 | `http://127.0.0.1:8080` | `/health/live`、`/health/ready` |
| Agent | `http://127.0.0.1:8000` | `/health/live`、`/health/ready` |
| H5 | `http://localhost:5173/` | - |
| 管理后台 | `http://127.0.0.1:5174/admin/` | - |

管理端开发代理可通过 `app/admin/.env` 的 `ADMIN_API_PROXY_TARGET` 修改。后端启动时由 Flyway 自动执行数据库迁移。

管理端和 H5 均使用 history 路由：管理端基础路径 `/admin/`，H5 基础路径 `/`，页面 URL 不带 `#`。例如 H5 首页 `/pages/chat/index`、管理端登录页 `/admin/login`。生产 Nginx 需要保留对应的 `index.html` 回退规则，以支持直接访问和刷新子页面。

本地 H5 连接线上后端时，在 `app/miniapp/.env` 设置 `VITE_API_BASE_URL=https://agent.wealans.top`，重启 H5 开发服务并打开 `http://localhost:5173/`。浏览器向本地 `/api/` 发请求，由 Vite 转发到线上；账号和聊天流共用此代理。使用 localhost 可兼容线上后端的 Secure Cookie，无需修改线上 Cookie 配置。

小程序构建：

```powershell
npm --prefix app/miniapp run build:mp-weixin
```

导入 `app/miniapp/dist/build/mp-weixin` 到微信开发者工具，并在 `src/manifest.json` 配置真实 AppID。定位入口按需请求授权；在微信平台完成定位相关声明与权限配置，并通过真机验证。H5 定位使用 HTTPS（localhost 可本地调试），拒绝授权或平台不可用时可输入城市与地点。

## 验证

```powershell
.\scripts\check.ps1
```

该脚本运行 Agent、后端、交通运行包、小程序和管理端测试、类型检查与构建。

跨服务联调使用本地模型协议替身，不消耗真实模型密钥：

```powershell
.\agents\.venv\Scripts\python.exe scripts/e2e.py
# 额外请求真实车来了搜索及路线规划上游：
.\agents\.venv\Scripts\python.exe scripts/e2e.py --live-transit
```

真实模型、腾讯地图 Key 和微信真机行为需要用自己的配置验收。

## 部署

从零安装环境、连接已有 MySQL / Redis、构建、启动、发布与排障，按 [完整部署指南](docs/DEPLOYMENT.md) 顺序执行，无需 Docker。

当前端口：miniapp 的 H5 网页 `80`、管理后台 `8864`、Java 后端 `8080`、Python Agent `8000`。两个前端的 `/api/` 均由 Nginx 转发到本机后端；后台访问 `http://服务器地址:8864/admin/`。

HTTPS 配置已提供于 `deploy/nginx/luxiango-https.conf`，域名为 `agent.wealans.top`：H5/API 使用 `443`，`80` 跳转 HTTPS，后台使用 `https://agent.wealans.top:8864/admin/`。按 [部署指南第 12 节](docs/DEPLOYMENT.md#12-为-agentwealanstop-启用-https)先签发证书，再替换站点配置，并设置 `COOKIE_SECURE=true`。续期重载钩子为 `deploy/renew-nginx.sh`。

### 1. 构建产物

```powershell
mvn -f backend/pom.xml package
npm --prefix app/admin run build
npm --prefix app/miniapp run build:h5
npm --prefix app/miniapp run build:mp-weixin
```

### 2. 准备运行环境

参考 `deploy/.env.example` 创建发布环境配置，例如 `/etc/luxiango/runtime.env`，至少填写：

- 后端与 Agent 共用的 `AGENT_API_TOKEN`
- MySQL：`MYSQL_URL`、`MYSQL_USER`、`MYSQL_PASSWORD`
- Redis：`REDIS_HOST`、`REDIS_PORT`、`REDIS_PASSWORD`、`REDIS_DATABASE`、`REDIS_NAMESPACE`
- 模型：`MODEL_BASE_URL`、`MODEL_NAME`、`MODEL_API_KEY`
- 管理员：`ADMIN_BOOTSTRAP_USERNAME`、`ADMIN_BOOTSTRAP_PASSWORD`；当前 HTTP 使用 `COOKIE_SECURE=false`，两个前端启用 HTTPS 后改为 `true`
- 腾讯地图（可选）：`TENCENT_MAP_ENABLED`、`TENCENT_MAP_KEY`
- 微信登录（可选）：`WECHAT_APP_ID`、`WECHAT_APP_SECRET`

直接填写服务器已有的 MySQL / Redis 连接，提前创建 `luxiango` 数据库并配置应用账号的迁移与读写权限。后端启动时自动执行 Flyway 迁移。发布配置通过 Bash 加载，`MYSQL_URL` 等包含特殊字符的值必须正确加引号。

### 3. 启动进程

```bash
set -a
. /etc/luxiango/runtime.env
set +a

pm2 start deploy/ecosystem.config.cjs
pm2 save
```

PM2 管理后端和 Agent，交通能力内置在 Agent 中；修改环境变量后重新加载配置，再执行：

```bash
pm2 restart deploy/ecosystem.config.cjs --update-env
```

### 4. 配置 Nginx

使用 `deploy/nginx/luxiango.conf` 作为示例，替换两个站点的域名或 IP，并将 `deploy/nginx/luxiango-api.conf` 安装到 `/etc/nginx/snippets/luxiango-api.conf`：

- `80` 托管 H5，静态目录为 `/var/www/luxiango/h5/`；
- `8864` 托管管理端，保留构建路径 `/admin/`；
- `/api/` 转发到后端；
- `/api/v1/chat/stream` 关闭响应缓冲和压缩；
- `/admin/` 托管管理端静态资源，部署目录为 `/var/www/luxiango/admin/`。

当前示例使用 HTTP 供指定端口联调。微信真机与 H5 定位需要 HTTPS；两个前端切换 HTTPS 后设置 `COOKIE_SECURE=true`。MySQL 和 Redis 不暴露公网。

## 文档

- [从零部署：已有数据库与固定端口](docs/DEPLOYMENT.md)
- [管理后台与账号](docs/ADMIN.md)
- [运行与部署](docs/DEVELOPMENT.md)
- [架构设计](docs/LUXIANGO_ARCHITECTURE.md)
- [LangGraph 状态图设计](docs/Agents.md)
- [人机交互](docs/HUMAN_IN_LOOP.md)
- [腾讯地图接入](docs/TENCENT_MAP.md)
- [车来了接入记录](docs/CHELAILE_INTEGRATION.md)
