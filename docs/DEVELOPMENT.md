# 运行与部署

更新日期：2026-12-15。

## 运行约定

后端采用 JDK 21、Spring Boot 4.1.1 和虚拟线程；Agent 采用 Python 3.12，Python 完整依赖由 `agents/uv.lock` 固定；前端 uni-app 编译器各包统一为 `3.0.0-5030920261208003`，使用其精确要求的 Vite 5.2.8，npm 锁文件随工程保存。

前端类型检查使用 TypeScript 6.0.3 和 vue-tsc 3.4.1。`tsconfig.json` 使用独立配置、`moduleResolution: Bundler` 与 `verbatimModuleSyntax`，保留 Vue 的 JSX、隔离模块和严格检查选项，不再继承会注入已删除选项的旧版 `@vue/tsconfig`。编辑器也应选择项目内的 TypeScript 版本。

模型通过 `models.create_model` 统一初始化。当前使用的 `ChatOpenAI` 不保留 DeepSeek 专用的 `reasoning_content`；DeepSeek 官方端点会附加 `thinking.type=disabled`，避免工具结果或人机恢复后的合成工具消息触发 400。其他模型端点不附加此参数。若后续需要思考模式，应接入可完整保留供应商推理字段的适配器，不能用空字段伪造回传。协议说明见 [DeepSeek 思考模式](https://api-docs.deepseek.com/guides/thinking_mode/)。

默认限制为请求体 64 KiB、历史 40 条、单条消息 8,000 字符、用户上下文合计 16,000 字符；Agent 每轮最多四次实际业务工具调用，`MAX_PLANNING_STEPS=12` 分别限制分析、规划、整合、回答各角色的调用次数，每次模型输出最多 1,024 tokens。人机确认和结构化交接不扣查询次数，有效补充后刷新本轮预算。上下文限制按字符处理，不代表模型完整 token 窗口；模型仍可能拒绝超出自身限制的请求。

四 Agent 使用同一模型配置、独立提示词和工具权限，按“分析 → 规划 → 整合 → 回答”执行；分析与整合通过校验后的结构化数据交接，整合可退回规划补查，只有回答输出正文。正常完成通常至少四次模型调用，延迟与 token 比原两阶段增加，总时长仍受下述超时限制。职责、提示词目录和交接格式见 [四 Agent 工作流](AGENT_WORKFLOW.md)。

路线规划使用一个聚合工具：内部最多发起一次城市查询、两次地点查询和一次规划查询，两端地点并行解析。无需增加模型工具次数预算；同名地点通过人机确认恢复原图线程。工具只使用标记为 GCJ-02 的有效地点坐标；若只有 WGS-84 或缺失坐标，会要求提供其他地址或地标，不做坐标猜测或未经验证的转换。

Agent 单轮总时长默认 120 秒，后端 125 秒，小程序请求 140 秒；后端每 10 秒发送注释心跳。后端同时最多处理 16 轮请求，Agent 最多八轮；容量用尽时明确拒绝新请求。模型和工具调用不自动重试，避免重复消耗。

用户消息、部分回复及完成状态在页面内存中保存。切后台或离开页面会中断本轮接收，保留的失败回复可主动重试；刷新后清空。仅完成的轮次进入下一轮上下文。系统和工具角色、模型配置、密钥不能通过公开聊天请求覆盖。

路线信息收集使用 LangGraph `interrupt()`、`Command(resume=...)` 和内存 checkpointer。`input_required` 事件携带缺失字段、问题及随机恢复凭据，随后 `done` 结束当前连接；用户回复时页面自动附上 `resume_token`。单个确认凭据仅可使用一次，默认有效期 900 秒，最多保留 128 个暂停线程，可通过 `HUMAN_INPUT_TTL_SECONDS` 和 `MAX_PENDING_INPUTS` 调整。取消、完成和执行失败都会清理检查点；过期线程在后续请求时清理，Agent 重启会丢失全部暂停状态。未知或已使用的凭据返回 `HITL_EXPIRED`，页面会清除旧凭据，用户可重新发送需求。

确认卡片由 Agent 自主通过 `request_human_input` 结构化输出，位于聊天输入框上方；每步只展示一项，支持进度、返回、下一步、取消和提交。四个阶段只要存在不确定、歧义、信息缺失或待选择内容，都必须通过卡片询问，不能自行猜测或仅以普通文字追问结束。字段、选项和条件项按需求生成，不固定追加偏好或日期，不重复询问已确认且未变化的信息。服务端仅校验通用契约与已保存卡片；提交值保持字符串/数组类型交还模型，从分析 Agent 重新检查需求。`HITL_VALIDATION` 保留凭据供修正；格式错误由原角色在 `MAX_PLANNING_STEPS` 内修正，不消耗 `MAX_TOOL_CALLS`。详见 [自主人机交互](HUMAN_IN_LOOP.md)。

## 控制台用量统计

Agent 的 `UsageMiddleware` 只统计 `POST /internal/v1/chat/stream`，覆盖完整 SSE 生命周期。在正常完成、等待人机确认、异常或断线后输出一次 JSON 到标准输出，健康检查不输出：

```json
{"total_token": 1234, "search_count": 2}
```

`total_token` 为本次请求所有模型调用的供应商已报告 token 总和，包括分析、规划、整合、回答及各阶段修复的输入与输出；回调按模型运行 ID 去重。客户端已请求流式用量数据，不按文本长度估算；供应商未报告或断线前尚未回传的用量无法统计，不代表没有计费。

`search_count` 按实际发起的搜索调用计数，改写及失败/超时请求均计入；禁用搜索、预算拒绝、人机确认和车来了交通查询不计入。每次发送或恢复是独立统计，并发请求通过上下文隔离，不跨轮累计。

统计不进入 SSE，也不输出对话、密钥或原始模型响应。当前只打印控制台，不写数据库或返回给前端。修改后由开发者在自己的终端重启 Agent 加载。

## 本地启动与测试

可选联网搜索使用博查 Web Search。默认关闭；启用时在 Agent 环境设置 `WEB_SEARCH_ENABLED=true` 和 `BOCHA_API_KEY`，重启后通过 `/health/ready` 查看 `web_search` 配置状态，探测不消耗额度。默认单次八秒、累计二十秒、每轮两次、每次最多五条；模型和搜索密钥仅保存在 Agent。架构、SSE 新事件、来源展示及失败处理见 [联网搜索方案](WEB_SEARCH.md)。部署模板也包含这些默认值。

Windows 启动入口见 [README](../README.md)。`scripts/dev.ps1` 只对当前进程加载所选服务目录的 `.env`。后端通过 Spring Boot 配置导入读取当前工作目录的 `.env` 和仓库根目录启动时的 `backend/.env`，后者优先；后端文件使用不带引号的 `KEY=value`（Java properties 格式），进程环境变量可覆盖文件配置。直接执行 Node 命令不会自动读取 `.env`；Agent 的 Settings 从其工作目录读取 `.env`，也支持进程环境变量覆盖。修改配置后重启对应进程。

Linux 可分别在各服务目录运行以下命令，启动前加载对应环境配置：

```bash
# chelaile-api-server/
npm ci --omit=dev --ignore-scripts
node dist/api/server.js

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

各命令是独立终端的启动步骤。Java 和 Python 的 `/health/ready` 只检查本地必要配置，不主动调用付费模型；服务就绪不能代替实际聊天验收。车来了使用 `/v1/health`，启用 API Key 后附带凭据。

本地模型协议替身只存在于 `scripts/e2e.py`，用于自动测试真实跨服务链路。正常服务没有自动模拟模式，缺少模型配置时不会伪造回答。

## PM2 与 Nginx

部署前准备各工程的依赖、后端 JAR、模型服务配置及 HTTPS 证书。将 `deploy/.env.example` 的值存放在发布目录外的配置文件，例如 `/etc/luxiango/runtime.env`；替换内部凭据和模型密钥。

```bash
set -a
. /etc/luxiango/runtime.env
set +a
pm2 start deploy/ecosystem.config.cjs
pm2 save
```

PM2 配置不会自动加载 `.env`。必要时设置 `PYTHON_BIN`、`JAVA_BIN` 为实际解释器绝对路径，确保它们在部署用户下可执行。更新环境后使用 `pm2 restart deploy/ecosystem.config.cjs --update-env`，开机启动按服务器的 PM2 配置完成。

`deploy/nginx/luxiango.conf` 是待填域名和证书路径的示例，只公开聊天接口。后端、Agent 和车来了监听内网或本机，流式路径关闭缓冲和压缩，代理等待时间覆盖服务端执行时长；客户端断线后各层释放连接，不保存后台任务。将小程序请求地址指向 Nginx 的 HTTPS 域名。

## 当前验证与限制

- 已验证前后端及交通运行包的自动测试、H5/微信小程序构建，以及真实车来了城市、搜索和路线规划接口；自动回归使用本地模型及博查协议替身。另已验证一次真实博查查询和一次真实模型 + 博查联合查询，覆盖官方入口、流式来源及引用编号。
- 模型凭据和微信 AppID 需按运行环境配置；未完成微信开发者工具及真机验收，需要检查实际模型的工具调用兼容性、小程序分块请求和 HTTPS 域名。
- 交通运行包已做兼容依赖更新，`npm audit --omit=dev` 仍报告 Zod 3 的一项高危告警，修复需要跨大版本验证。uni-app 官方精确依赖组合也存在传递依赖审计告警，未强制替换其编译器锁定依赖。当前工程用于开发联调，正式部署前需在兼容升级后重新完成审计与构建验证。
- 未实施账号体系、数据库、多实例共享状态或重启后的任务恢复；人机确认只在同一 Agent 进程内恢复。实时到站、未来时刻和跨城等问题可在启用搜索后提供网页参考，不能视为精确规划或实时查询。真实博查及模型联调需要各自有效凭据，离线夹具验收不代表真实检索质量或微信真机验收。
