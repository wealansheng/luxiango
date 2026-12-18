# 路享 Go · Luxiango

公共交通聊天助手：uni-app 小程序 / H5 发送消息，Spring Boot 提供 API 与 SSE 转发，Python Agent 使用 LangChain / LangGraph 调用交通与地图服务并生成回复。MySQL 保存账号、会话和用量，Redis 保存登录态、会话锁、确认数据和用量快照。

## 当前功能

### 聊天与路线

- 支持当前出发的同城公交、地铁路线规划，以及城市、线路、站点、地点搜索。
- 支持推荐、少换乘、少步行和按耗时排序的路线偏好。
- 腾讯地图为可选规划兜底：主交通无覆盖、缺少地点、无路线或异常时自动尝试；返回路线卡片，H5 可打开地图路线，微信小程序可查看目的地和复制链接。
- 支持路线回复的独立检查子 Agent，未通过检查的路线不会作为可行方案发布。
- 助手回复按 Markdown 渲染，流式输出，支持代码块复制、链接打开和失败重试。
- 当前不支持实时到站、未来时刻班次、跨城规划、票价和时刻表。

### 人机交互

- 不假定用户所在城市；城市、起点、终点、同名地点等必要信息缺失时，通过 `request_human_input` 卡片追问。
- 城市字段由用户输入城市名；同名地点、地址等真实候选优先提供单选或多选，而不是让用户填空。
- 卡片支持分步填写、上一步 / 下一步、取消、条件字段和进度显示；提交后恢复原规划流程。
- 城市、起终点、路线偏好等信息由 Agent 根据上下文和真实候选生成，不依赖固定表单模板。

### 管理后台与账号

- H5 和微信小程序均需登录，支持 H5 扫码登录、小程序确认登录、用户名密码登录和账号绑定。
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
npm --prefix chelaile-api-server ci --omit=dev --ignore-scripts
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
Copy-Item chelaile-api-server/.env.example chelaile-api-server/.env
Copy-Item app/miniapp/.env.example app/miniapp/.env
```

创建 MySQL 数据库：

```sql
CREATE DATABASE IF NOT EXISTS luxiango CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
```

按需填写以下配置：

- `backend/.env`：`MYSQL_URL`、`MYSQL_USER`、`MYSQL_PASSWORD`、`REDIS_*`、`AGENT_BASE_URL`、`AGENT_API_TOKEN`、首次管理员 `ADMIN_BOOTSTRAP_USERNAME` / `ADMIN_BOOTSTRAP_PASSWORD`；本地 HTTP 设置 `COOKIE_SECURE=false`。
- `agents/.env`：`MODEL_API_KEY`、`MODEL_BASE_URL`、`MODEL_NAME`、`AGENT_API_TOKEN`、`CHELAILE_BASE_URL`、`REDIS_*`。
- `chelaile-api-server/.env`：`PORT`、`DATA_DIR`、可选 `API_KEY`。
- `app/miniapp/.env`：H5 开发留空 `VITE_API_BASE_URL`；真机或生产填写可访问的 HTTPS 后端地址。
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

### 3. 启动服务

分别在独立终端执行：

```powershell
.\scripts\dev.ps1 chelaile
.\scripts\dev.ps1 agents
.\scripts\dev.ps1 backend
.\scripts\dev.ps1 miniapp
.\scripts\dev.ps1 admin
```

| 服务 | 地址 | 健康检查 |
| --- | --- | --- |
| 后端 | `http://127.0.0.1:8080` | `/health/live`、`/health/ready` |
| Agent | `http://127.0.0.1:8000` | `/health/live`、`/health/ready` |
| 车来了 | `http://127.0.0.1:8787` | `/v1/health` |
| H5 | `http://127.0.0.1:5173/` | - |
| 管理后台 | `http://127.0.0.1:5174/admin/` | - |

管理端开发代理可通过 `app/admin/.env` 的 `ADMIN_API_PROXY_TARGET` 修改。后端启动时由 Flyway 自动执行数据库迁移。

小程序构建：

```powershell
npm --prefix app/miniapp run build:mp-weixin
```

导入 `app/miniapp/dist/build/mp-weixin` 到微信开发者工具，并在 `src/manifest.json` 配置真实 AppID。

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
- 管理员：`ADMIN_BOOTSTRAP_USERNAME`、`ADMIN_BOOTSTRAP_PASSWORD`、`COOKIE_SECURE=true`
- 腾讯地图（可选）：`TENCENT_MAP_ENABLED`、`TENCENT_MAP_KEY`
- 微信登录（可选）：`WECHAT_APP_ID`、`WECHAT_APP_SECRET`

没有本地 MySQL / Redis 时，可使用 `deploy/compose.yml` 启动基础设施：

```bash
docker compose --env-file deploy/.env -f deploy/compose.yml up -d
```

### 3. 启动进程

```bash
set -a
. /etc/luxiango/runtime.env
set +a

pm2 start deploy/ecosystem.config.cjs
pm2 save
```

PM2 管理后端、Agent 和车来了服务；修改环境变量后执行：

```bash
pm2 restart deploy/ecosystem.config.cjs --update-env
```

### 4. 配置 Nginx

使用 `deploy/nginx/luxiango.conf` 作为示例，替换域名和证书路径：

- `/api/` 转发到后端；
- `/api/v1/chat/stream` 关闭响应缓冲和压缩；
- `/admin/` 托管管理端静态资源，部署目录为 `/var/www/luxiango/admin/`。

生产环境必须使用 HTTPS，并设置 `COOKIE_SECURE=true`；MySQL 和 Redis 不暴露公网。

## 文档

- [管理后台与账号](docs/ADMIN.md)
- [运行与部署](docs/DEVELOPMENT.md)
- [架构设计](docs/LUXIANGO_ARCHITECTURE.md)
- [人机交互](docs/HUMAN_IN_LOOP.md)
- [腾讯地图接入](docs/TENCENT_MAP.md)
- [车来了接入记录](docs/CHELAILE_INTEGRATION.md)
