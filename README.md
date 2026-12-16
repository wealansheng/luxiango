# 路享 Go · Luxiango

按 [首版架构](docs/LUXIANGO_ARCHITECTURE.md) 建立的公共交通聊天项目：uni-app 小程序发送消息，Spring Boot 转发 SSE，Python 使用 LangChain / LangGraph 按需调用车来了服务并生成回复。使用 MySQL 持久化用户与会话，Redis 保存登录态和短期执行信息。

当前 Agent 已接入城市查询、线路/站点/地点搜索，以及当前出发的同城公交和地铁路线规划。支持可选腾讯地图规划兜底和路线卡片，已接入账号与历史会话；实时到站尚未接入聊天流程。


启用地图后，路线所需站点或地点缺失、无覆盖、无路线或交通异常时先尝试腾讯地图结构化公交规划，；同名地点仍先确认。H5 可打开完整地图路线，微信小程序可查看目的地和复制路线链接。配置与两端边界见 [腾讯地图接入](docs/TENCENT_MAP.md)。

可以直接问“上海从人民广场到虹桥火车站，少走路”，继续追问“改成少换乘”。Agent 会结合当前页面历史使用已确认的城市和起终点重新规划；不假定用户所在城市，缺少城市、起点、终点或需要确认同名地点时，通过卡片向用户追问：城市由用户输入城市名，同名地点/地址等有真实候选时优先提供选项让用户选择，不直接猜测。缺少信息或地点重名时暂停，在输入框上方展示分步确认卡片。卡片每次只显示一项输入、单选或多选，支持“上一步 / 下一步”、动态步骤进度（如 `1/3`）及取消；返回时保留填写内容，最后一步提交后继续规划，也可直接聊天补充。路线回复包括线路、上下车站，以及按用户选择展示的耗时、步行距离和换乘信息。

人机交互由 Agent 自主决定，通过 `request_human_input` 结构化输出本次需要的问题和卡片。城市、起终点、预算、天数、兴趣等均可按需生成，不固定追加路线偏好或日期表单；已有信息足够时直接查询或回答。提交后结构化值交回 Agent 继续判断，也可直接聊天补充或取消。暂停状态保存在 Agent 内存中，默认 15 分钟过期，重启后失效。协议和例子见 [自主人机交互](docs/HUMAN_IN_LOOP.md)。

助手回复按 Markdown 渲染，支持标题、粗体/斜体/删除线、行内代码、代码块、有序/无序及嵌套列表、任务列表、引用、表格、分隔线和链接；H5 与微信小程序共用原生组件实现，不使用 `v-html`。`answer_delta` 到达时即时重新解析并渐进显示，未闭合的代码块与强调标记在流式过程中也不会阻塞渲染。链接限定 HTTP(S) 地址，H5 新窗口打开，微信小程序复制链接；代码块可一键复制。

## 管理后台与账号

新增 Vue 3 + Element Plus 管理端 `app/admin`，支持 RBAC、用户与会话管理、字典、日志、用量和服务状态。Agent 用量中间件按请求记录 `total_token`、模型调用次数、各工具执行次数及腾讯地图 API 请求次数；每次工具调用还记录名称、参数、结果摘要、状态和耗时，可在管理端会话记录的每一轮中查看。管理端“系统概览”展示腾讯地图 API 调用次数与工具执行次数，“服务状态”展示腾讯地图各端点的最近调用状态。后端按 Controller / DTO / VO / Service / Impl / Mapper / Entity 分层，使用 MyBatis-Plus Lambda。H5 和小程序均需登录，支持个人小程序确认后完成 H5 扫码登录，以及用户名密码账号绑定。配置、建库、启动、接口与验收见 [管理后台说明](docs/ADMIN.md)。

## 本地启动

环境：Node.js 22、JDK 21、Maven 3.9、Python 3.12、uv、MySQL 和 Redis。各步骤从仓库根目录运行，PowerShell 示例见下方。

先安装依赖并构建后端：

```powershell
npm --prefix chelaile-api-server ci --omit=dev --ignore-scripts
uv sync --project agents --locked
mvn -f backend/pom.xml package
npm --prefix app/miniapp ci --ignore-scripts
npm --prefix app/admin ci --ignore-scripts
```

复制配置模板，已有配置时保留自己的文件：

```powershell
Copy-Item agents/.env.example agents/.env
Copy-Item backend/.env.example backend/.env
Copy-Item chelaile-api-server/.env.example chelaile-api-server/.env
Copy-Item app/miniapp/.env.example app/miniapp/.env
```

在 `agents/.env` 中填写 `MODEL_API_KEY`、`MODEL_BASE_URL` 和 `MODEL_NAME`。模型必须支持 OpenAI Chat Completions 兼容接口、工具调用和流式输出。后端和 Agent 的 `AGENT_API_TOKEN` 必须相同；模板值仅用于本地开发。没有模型凭据时 Agent 存活检查可通过，就绪检查及聊天会提示未配置。


地图默认关闭。在 `agents/.env` 设置 `TENCENT_MAP_ENABLED=true`、`TENCENT_MAP_KEY` 后重启 Agent；地图 Key 需具备地点搜索与公交 WebService 权限，只放服务端。H5 采用地图 HTTPS 链接，微信使用原生查看位置，无需下发该 Key。

分别在独立终端运行（先按管理后台说明建库并配置连接与首次管理员密码）：

```powershell
.\scripts\dev.ps1 chelaile
.\scripts\dev.ps1 agents
.\scripts\dev.ps1 backend
.\scripts\dev.ps1 miniapp
.\scripts\dev.ps1 admin
```

该脚本显式加载所选服务目录的 `.env`，不输出配置值。后端也支持从仓库根目录或 `backend/` 直接启动时自动加载 `backend/.env`；后端配置使用不带引号的 `KEY=value`，进程环境变量优先。修改配置后需要重启对应服务。打开 [H5 开发页面](http://127.0.0.1:5173/)，其 `/api` 请求由 Vite 转发到后端。

| 服务 | 本地地址 | 健康检查 |
| --- | --- | --- |
| 后端 | `http://127.0.0.1:8080` | `/health/live`、`/health/ready` |
| Agent | `http://127.0.0.1:8000` | `/health/live`、`/health/ready` |
| 车来了 | `http://127.0.0.1:8787` | `/v1/health`，启用 API Key 后需相应请求头 |

小程序编译使用 `npm --prefix app/miniapp run build:mp-weixin`，然后在微信开发者工具导入 `app/miniapp/dist/build/mp-weixin`。微信 AppID 填在 `src/manifest.json` 的 `mp-weixin.appid`，顶层 `appid` 属于 DCloud；微信节点留空会编译成 `touristappid`。修改后重新编译，并在开发者工具重新导入上述构建目录，确认项目详情显示真实 AppID；登录微信需具备该小程序的开发权限。分块请求要求基础库至少 2.20.2。真机使用可访问的 HTTPS 后端地址，设置 `VITE_API_BASE_URL` 并配置微信 request 合法域名，重新编译后验证。

## 验证

安装依赖后执行 `.\scripts\check.ps1`：运行 Agent、后端、交通运行包和前端测试，进行前端类型检查，并构建 JAR、H5 和微信小程序。

跨服务联调使用真实 Java、真实 LangGraph 和已导入的车来了 HTTP 服务，仅模型采用本地 OpenAI 协议替身，不使用付费模型密钥：

```powershell
.\agents\.venv\Scripts\python.exe scripts/e2e.py
# 额外请求真实车来了搜索及路线规划上游：
.\agents\.venv\Scripts\python.exe scripts/e2e.py --live-transit
```

脚本使用临时端口和配置，结束后关闭所有测试进程。验证城市查询、上海 71 路搜索、人民广场至虹桥火车站的路线规划、模型故障返回及非法消息拒绝。正式模型接入和微信真机行为仍需使用自己的配置验收。

## 接口与部署

对外接口为 `POST /api/v1/chat/stream`，内部接口为 `POST /internal/v1/chat/stream`，公开事件包括 `answer_delta`、`status`、`route`、`input_required`、`done` 和 `error`。Agent 还会发送内部 `tool_log` 事件，仅由后端消费并写入会话记录，不转发给公开聊天流。页面自动保存人机确认事件返回的凭据，在下一次发送时使用 `resume_token` 恢复。请求示例、失败处理和上下文限制见 [架构文档](docs/LUXIANGO_ARCHITECTURE.md)。

交通服务是从同级仓库导入的 v2.0.0 运行包，来源、产物校验及真实接口见 [接入记录](docs/CHELAILE_INTEGRATION.md)。部署配置和已知限制见 [运行与部署](docs/DEVELOPMENT.md)。
