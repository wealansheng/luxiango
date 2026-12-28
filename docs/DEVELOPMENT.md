# 运行与部署

## SSE 正文展示

前端按收到的 `answer_delta` 追加正文，Java 每帧刷新，Nginx 聊天路径关闭缓冲。Agent 的正文先生成并通过审核，再拆成小段经 SSE 发布；短回复按字符渐进展示，长回复增加每段字符数，将额外展示时间控制在约三秒内。审核前的模型草稿和内部推理不对外发送，因此正文首段仍需等待生成与审核完成。确认问题也分段展示，随后发送确认卡片。

不要以 SSE 原文中是否出现连续完整句子判断流式正确性；应按事件拼接正文，并验证第一帧早于最后一帧到达。Unicode 组合字符和联结 emoji 保持完整，断线或取消后停止发送。

更新日期：2026-12-16。

## 运行约定

后端采用 JDK 21、Spring Boot 4.1.1 和虚拟线程；Agent 采用 Python 3.12，Python 完整依赖由 `agents/uv.lock` 固定；前端 uni-app 编译器各包统一为 `3.0.0-5030920261208003`，使用其精确要求的 Vite 5.2.8，npm 锁文件随工程保存。

前端类型检查使用 TypeScript 6.0.3 和 vue-tsc 3.4.1。`tsconfig.json` 使用独立配置、`moduleResolution: Bundler` 与 `verbatimModuleSyntax`，保留 Vue 的 JSX、隔离模块和严格检查选项，不再继承会注入已删除选项的旧版 `@vue/tsconfig`。编辑器也应选择项目内的 TypeScript 版本。

助手 Markdown 使用固定版本的 `markdown-it` 解析，再转换为 H5/微信通用的 `rich-text` 节点数组。保留列表、引用中的嵌套结构，支持标题、粗体、斜体、删除线、引用式链接和表格；独立代码块可复制，宽表格和代码可横向滚动。SSE 增量到来时更新渲染，未闭合围栏仍展示代码，发送给模型的历史保留 Markdown 原文。关闭原始 HTML，远程图片仅显示说明文字；合法 HTTP(S) 链接在正文下方提供原生操作按钮，H5 打开、小程序复制，不依赖富文本内部节点的点击事件。

模型通过 `models.create_model` 统一初始化。当前使用的 `ChatOpenAI` 不保留 DeepSeek 专用的 `reasoning_content`；DeepSeek 官方端点会附加 `thinking.type=disabled`，避免工具结果或人机恢复后的合成工具消息触发 400。其他模型端点不附加此参数。若后续需要思考模式，应接入可完整保留供应商推理字段的适配器，不能用空字段伪造回传。协议说明见 [DeepSeek 思考模式](https://api-docs.deepseek.com/guides/thinking_mode/)。

默认限制为请求体 64 KiB、历史 40 条、单条消息 8,000 字符、用户上下文合计 16,000 字符；Agent 每轮最多四次实际业务工具调用，`MAX_PLANNING_STEPS=12` 分别限制分析、规划、整合、回答各角色的调用次数，每次模型输出最多 1,024 tokens。人机确认和结构化交接不扣查询次数，有效补充后刷新本轮预算。上下文限制按字符处理，不代表模型完整 token 窗口；模型仍可能拒绝超出自身限制的请求。

四 Agent 使用同一模型配置、独立提示词和工具权限，按“分析 → 规划 → 整合 → 回答”执行；分析与整合通过校验后的结构化数据交接，整合可退回规划补查，只有回答输出正文。正常完成通常包括四个角色调用及一次独立回复检查，延迟与 token 随实际调用增加，总时长仍受下述超时限制。职责、提示词目录和交接格式见 [四 Agent 工作流](AGENT_WORKFLOW.md)。

路线规划使用一个聚合工具：内部最多发起一次城市查询、两次地点查询和一次规划查询，两端地点并行解析；主交通无覆盖、缺地点、无路线或异常时按配置尝试腾讯地图公交规划。无需增加模型工具次数预算；同名地点通过人机确认恢复原图线程。工具只使用标记为 GCJ-02 的有效地点坐标；若只有 WGS-84 或缺失坐标，会要求提供其他地址或地标，不做坐标猜测或未经验证的转换。

Agent 单轮总时长默认 120 秒，后端 125 秒，小程序请求 140 秒；后端每 10 秒发送注释心跳。后端同时最多处理 16 轮请求，Agent 最多八轮；容量用尽时明确拒绝新请求。模型和工具调用不自动重试，避免重复消耗。

登录用户的历史会话保存在 MySQL，页面刷新或重新打开会话时可通过会话详情恢复已保存轮次和待确认卡片；页面内存仍只保存本轮输入、流式内容和接收状态，切后台或离开页面会中断本轮接收，失败回复可主动重试。后端从 MySQL 组装已完成及等待确认的轮次作为后续模型上下文，失败、中断和超时轮次不进入历史。客户端旧 `messages` 字段可被兼容接收，但不会进入模型上下文。系统和工具角色、模型配置、密钥不能通过公开聊天请求覆盖。

路线信息收集使用 LangGraph `interrupt()`、`Command(resume=...)` 和内存 checkpointer。`input_required` 事件携带缺失字段、问题及随机恢复凭据，随后 `done` 结束当前连接；用户回复时页面自动附上 `resume_token`。单个确认凭据仅可使用一次，默认有效期 900 秒，最多保留 128 个暂停线程，可通过 `HUMAN_INPUT_TTL_SECONDS` 和 `MAX_PENDING_INPUTS` 调整。取消、完成和执行失败都会清理检查点；过期线程在后续请求时清理，Agent 重启会丢失全部暂停状态。未知或已使用的凭据返回 `HITL_EXPIRED`，页面会清除旧凭据，用户可重新发送需求。

确认卡片由 Agent 自主通过 `request_human_input` 结构化输出，位于聊天输入框上方；每步只展示一项，支持进度、返回、下一步、取消和提交。四个阶段只要存在不确定、歧义、信息缺失或待选择内容，都必须通过卡片询问，不能自行猜测或仅以普通文字追问结束。字段、选项和条件项按需求生成，不固定追加偏好或日期，不重复询问已确认且未变化的信息。服务端仅校验通用契约与已保存卡片；提交值保持字符串/数组类型交还模型，从分析 Agent 重新检查需求。`HITL_VALIDATION` 保留凭据供修正；格式错误由原角色在 `MAX_PLANNING_STEPS` 内修正，不消耗 `MAX_TOOL_CALLS`。详见 [自主人机交互](HUMAN_IN_LOOP.md)。

## 用量与工具日志

Agent 的 `UsageMiddleware` 只统计 `POST /internal/v1/chat/stream`，覆盖完整 SSE 生命周期。在正常完成、等待人机确认、异常或断线后生成一次用量快照，通过 Redis 回传后端，**不再向控制台输出**。快照示例：

```json
{"total_token": 1234, "model_calls": 3, "tool_calls": 2, "tool_counts": {"plan_transit_route": 1, "request_human_input": 1}, "tencent_api_calls": 3, "tencent_api_counts": {"place_search": 2, "transit": 1}}
```

`total_token` 为本次请求所有模型调用的供应商已报告 token 总和，包括分析、规划、整合、回答、独立回复检查及各阶段修复的输入与输出；回调按模型运行 ID 去重。客户端已请求流式用量数据，不按文本长度估算；供应商未报告或断线前尚未回传的用量无法统计，不代表没有计费。

`model_calls` 按模型运行 ID 去重计数。`tool_counts` 只统计实际执行的工具（含失败和取消），`request_human_input` 发起确认时计入一次；参数校验失败、被跳过或达到上限未执行的调用不计入，`tool_calls` 为各工具次数之和。`tencent_api_counts` 按实际发起的腾讯地图 WebService 请求计数（`place_search` 地点解析、`transit` 公交换乘，含失败与取消），`tencent_api_calls` 为其总和。每次发送或恢复是独立统计，并发请求通过上下文隔离，不跨轮累计。

每次工具调用处理结束时（成功、失败、参数无效或被跳过）生成内部 `tool_log` 业务事件，记录工具名、参数、结果摘要、状态（成功 / 失败 / 参数无效 / 已跳过）、错误码、耗时和开始时间；参数与结果各限制为 4000 字符，不记录密钥或原始上游错误。后端校验后写入当前轮次的 `artifacts.tool_logs`，**不转发到公开 SSE**，仅管理后台会话详情在 `chat:content:read` 权限下展示；普通用户的会话详情不返回该字段。用量快照同样通过 Redis 供后端每五秒幂等写入请求记录，管理端“系统概览 / 用量统计 / 请求记录调用明细”展示模型、工具与腾讯地图 API 调用次数，“服务状态”展示腾讯地图最近调用状态。修改后由开发者在自己的终端重启 Agent 加载。

## 本地启动与测试

管理端和 H5 统一使用 history 路由，分别以 `/admin/` 和 `/` 为基础路径；H5 首页为 `http://localhost:5173/pages/chat/index`，管理端登录页为 `http://127.0.0.1:5174/admin/login`。开发服务支持路由回退，生产环境使用仓库 Nginx 示例中的 `try_files` 规则，保证直接访问子页面和刷新时返回对应前端的 `index.html`。

本地 H5 可直接调试线上后端：在 `app/miniapp/.env` 设置 `VITE_API_BASE_URL=https://agent.wealans.top`，然后运行 `npm --prefix app/miniapp run dev:h5` 并打开 `http://localhost:5173/`。H5 开发时账号接口和聊天流都使用相对 `/api/`；Vite 默认代理到 `VITE_API_BASE_URL`，可用 `MINIAPP_API_PROXY_TARGET` 单独覆盖，均留空则代理到本机 8080。微信小程序和 H5 生产包继续按 `VITE_API_BASE_URL` 访问后端。

线上会话使用 Secure、SameSite=Strict Cookie，本地调试需通过 localhost 同源代理保持 Cookie 与 CSRF 链路；不要从本地 H5 直接跨域请求线上登录接口。代理仍校验线上 HTTPS 证书，线上 `COOKIE_SECURE=true` 保持不变。修改环境变量后重启 Vite。

可选地图兜底设置 `TENCENT_MAP_ENABLED=true`、`TENCENT_MAP_KEY`，默认单次八秒、地图分支总计二十秒。密钥只在 Agent 服务端，健康检查显示 `tencent_map` 的启用、配置与最近调用状态且不发起查询。微信使用原生目的地查看与复制路线链接，H5 打开地图 HTTPS 路线页面，不使用服务端 Key 初始化前端 SDK。地图实际请求次数计入 `tencent_api_counts`，完整配置和新 `route` 事件见 [腾讯地图接入](TENCENT_MAP.md)。

Windows 启动入口见 [README](../README.md)。`scripts/dev.ps1` 只对当前进程加载所选服务目录的 `.env`。后端通过 Spring Boot 配置导入读取当前工作目录的 `.env` 和仓库根目录启动时的 `backend/.env`，后者优先；后端文件使用不带引号的 `KEY=value`（Java properties 格式），进程环境变量可覆盖文件配置。直接执行 Node 命令不会自动读取 `.env`；Agent 的 Settings 从其工作目录读取 `.env`，也支持进程环境变量覆盖。修改配置后重启对应进程。

`scripts/dev.ps1 backend` 使用独立开发包 `backend/target/dev/luxiango-backend-0.1.0.jar`，在包缺失、无效或 `src/main`、`pom.xml` 更新时先执行 `mvn -Dbackend.build.directory=target/dev -DskipTests package`，构建失败不会启动旧包。独立目录避免覆盖仍被普通 JAR 启动进程占用的文件；常规 `mvn package` 和部署仍使用默认 `target`。新增 SSE 事件必须配套更新后端和前端；`tool_log` 为 Agent 与后端之间的内部事件，由后端写入会话记录而不转发给公开聊天流；仅运行 `mvn test` 不会更新可执行 JAR。格式校验失败时后端控制台记录 `agent_stream_invalid`、事件名、请求 ID 和异常类型，不记录聊天内容或原始帧。

启动脚本保持纯 ASCII，兼容 Windows PowerShell 5.1 的本地编码解析；避免无 BOM 的中文注释导致下一行赋值被吞掉。`scripts/tests/dev.test.ps1` 检查 UTF-8/CP936 解析及完整启动流程，模拟 Java/Maven 验证正常包、过期包和不完整包，不启动服务；该检查已纳入 `scripts/check.ps1`。

Linux 可分别在各服务目录运行以下命令，启动前加载对应环境配置：

```bash
# agents/
uv sync --locked
.venv/bin/python -m uvicorn luxiango_agents.main:app --host 127.0.0.1 --port 8000

# backend/
mvn package
java -jar target/luxiango-backend-0.1.0.jar

# app/miniapp/
npm ci --ignore-scripts
npm run dev:h5
```

各命令是独立终端的启动步骤。Java 和 Python 的 `/health/ready` 只检查本地必要配置，不主动调用付费模型；服务就绪不能代替实际聊天验收。车来了状态在 Agent `/health/ready` 的 `chelaile` 字段中，区分本地城市资源准备和最近上游调用。

本地模型协议替身只存在于 `scripts/e2e.py`，用于自动测试真实跨服务链路。正常服务没有自动模拟模式，缺少模型配置时不会伪造回答。

## PM2 与 Nginx

从零部署请按 [部署指南](DEPLOYMENT.md) 执行：直接连接已有 MySQL / Redis，无需 Docker；H5 使用 80，管理端使用 8864，后端使用 8080，Agent 使用 8000。

`agent.wealans.top` 的 HTTPS 配置位于 `deploy/nginx/luxiango-https.conf`；启用后 H5/API 使用 443、80 跳转到 HTTPS、管理端在 8864 使用 TLS。证书签发、Cookie 切换和续期步骤见部署指南第 12 节，启用前需先准备配置中引用的证书文件。

部署前准备各工程的依赖、后端 JAR 和模型服务配置。将 `deploy/.env.example` 的值存放在发布目录外的配置文件，例如 `/etc/luxiango/runtime.env`；替换内部凭据和模型密钥。配置文件通过 Bash 加载，数据库 URL 等特殊字符值必须正确引用。当前 HTTP 示例使用 `COOKIE_SECURE=false`；两个前端改为 HTTPS 后设为 `true`。

```bash
set -a
. /etc/luxiango/runtime.env
set +a
pm2 start deploy/ecosystem.config.cjs
pm2 save
```

PM2 配置不会自动加载 `.env`。必要时设置 `PYTHON_BIN`、`JAVA_BIN` 为实际解释器绝对路径，确保它们在部署用户下可执行。PM2 会转交 `deploy/.env.example` 中列出的 Agent/后端配置和运行限制变量（如 `MAX_BODY_BYTES`、`MAX_CONTEXT_CHARS`、`MAX_CONCURRENT_REQUESTS`、`REQUEST_TIMEOUT`、`REQUEST_TIMEOUT_SECONDS` 等）；修改后使用 `pm2 restart deploy/ecosystem.config.cjs --update-env` 重新加载环境，开机启动按服务器的 PM2 配置完成。

`deploy/nginx/luxiango.conf` 是待填域名或 IP 的 HTTP 示例，分别在 80 托管 H5、8864 托管管理端；两个站点均包含 `/etc/nginx/snippets/luxiango-api.conf`，该文件由 `deploy/nginx/luxiango-api.conf` 安装。后端和 Agent 监听本机，交通能力内置在 Agent 中；流式路径关闭缓冲和压缩，代理等待时间覆盖服务端执行时长。客户端断线后各层释放连接，不保存后台任务。微信真机与 H5 定位需另行配置 HTTPS，再将小程序请求地址指向可访问的 HTTPS 域名。

## 当前验证与限制

- 已验证前后端及交通运行包的自动测试、H5/微信小程序构建，以及真实车来了城市、搜索和路线规划接口；自动回归使用本地模型协议替身。真实腾讯地图接口及微信真机仍需使用自己的有效配置验收。
- 模型凭据和微信 AppID 需按运行环境配置；未完成微信开发者工具及真机验收，需要检查实际模型的工具调用兼容性、小程序分块请求和 HTTPS 域名。
- 交通运行包已做兼容依赖更新，`npm audit --omit=dev` 仍报告 Zod 3 的一项高危告警，修复需要跨大版本验证。uni-app 官方精确依赖组合也存在传递依赖审计告警，未强制替换其编译器锁定依赖。当前工程用于开发联调，正式部署前需在兼容升级后重新完成审计与构建验证。
- 实时到站、未来时刻和跨城等问题无法核实，不能视为精确规划或实时查询。模型、腾讯地图及微信真机验收需要各自有效凭据和设备，离线夹具验收不代表真实检索质量或微信真机验收。


## 管理后台、账号与持久化

账号、会话、请求明细、用量统计和工具调用日志保存在 MySQL；短期登录态、互斥锁、待确认卡片展示数据和用量快照使用 Redis。项目已提供 MyBatis-Plus 分层后端、中文管理端、两端登录与历史、个人小程序跳板扫码登录。当前配置、接口及验收以 [管理后台说明](ADMIN.md) 为准。

用量与工具日志不再输出到控制台：用量快照通过 Redis 写入请求记录，工具调用日志保存在会话轮次的 `artifacts.tool_logs` 中，由管理后台会话详情按轮次展示。Agent 的 LangGraph 检查点仍为单进程内存，重启后的待确认任务仍不能恢复。

## 附近查询与位置上下文

六项交通能力在 Python Agent 进程内执行。聊天请求的可选 `location` 使用 WGS-84、秒级 Unix 采集时间和精度；只绑定本轮或短期确认检查点，不写入文本历史或用户默认地址。五分钟后必须重新获取。定位授权失败时在聊天页输入城市和地点；手动地点优先于本轮设备位置。

城市与地标由真实搜索核验，GCJ-02 候选转换为 WGS-84 后查询附近。最近来车使用真实线路方向和站序，缺失 ETA 不推测。新增流程测试见 `agents/tests/test_upstream.py`、`app/miniapp/tests/location.test.ts`。可选实网验证：`agents/.venv/Scripts/python.exe scripts/transit_smoke.py`。
