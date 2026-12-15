# 运行与部署

更新日期：2026-12-15。

## 运行约定

后端采用 JDK 21、Spring Boot 4.1.1 和虚拟线程；Agent 采用 Python 3.12，Python 完整依赖由 `agents/uv.lock` 固定；前端 uni-app 编译器各包统一为 `3.0.0-5030920261208003`，使用其精确要求的 Vite 5.2.8，npm 锁文件随工程保存。

前端类型检查使用 TypeScript 6.0.3 和 vue-tsc 3.4.1。`tsconfig.json` 使用独立配置、`moduleResolution: Bundler` 与 `verbatimModuleSyntax`，保留 Vue 的 JSX、隔离模块和严格检查选项，不再继承会注入已删除选项的旧版 `@vue/tsconfig`。编辑器也应选择项目内的 TypeScript 版本。

默认限制为请求体 64 KiB、历史 40 条、单条消息 8,000 字符、用户上下文合计 16,000 字符；Agent 每轮最多四次工具调用、输出最多 1,024 tokens。上下文限制按字符预算处理，不代表模型的完整 token 窗口；模型仍可能拒绝超过自身限制的请求。

路线规划使用一个聚合工具：内部最多发起一次城市查询、两次地点查询和一次规划查询，两端地点并行解析。无需增加模型工具次数预算；同名地点通过人机确认恢复原图线程。工具只使用标记为 GCJ-02 的有效地点坐标；若只有 WGS-84 或缺失坐标，会要求提供其他地址或地标，不做坐标猜测或未经验证的转换。

Agent 单轮总时长默认 120 秒，后端 125 秒，小程序请求 140 秒；后端每 10 秒发送注释心跳。后端同时最多处理 16 轮请求，Agent 最多八轮；容量用尽时明确拒绝新请求。模型和工具调用不自动重试，避免重复消耗。

用户消息、部分回复及完成状态在页面内存中保存。切后台或离开页面会中断本轮接收，保留的失败回复可主动重试；刷新后清空。仅完成的轮次进入下一轮上下文。系统和工具角色、模型配置、密钥不能通过公开聊天请求覆盖。

路线信息收集使用 LangGraph `interrupt()`、`Command(resume=...)` 和内存 checkpointer。`input_required` 事件携带缺失字段、问题及随机恢复凭据，随后 `done` 结束当前连接；用户回复时页面自动附上 `resume_token`。单个确认凭据仅可使用一次，默认有效期 900 秒，最多保留 128 个暂停线程，可通过 `HUMAN_INPUT_TTL_SECONDS` 和 `MAX_PENDING_INPUTS` 调整。取消、完成和执行失败都会清理检查点；过期线程在后续请求时清理，Agent 重启会丢失全部暂停状态。未知或已使用的凭据返回 `HITL_EXPIRED`，页面会清除旧凭据，用户可重新发送需求。

确认卡片位于聊天输入框上方，每步仅展示一个文本输入、单选或多选控件，显示当前步数 / 总步数，支持上一步、下一步和取消。前后切换保留值；只在当前项校验通过后前进，最后一步才发出带 `human_input` 的请求，中间切换不访问服务端。选择“其他地点”时增加手动输入步骤，进度随可见字段动态变化。用户可选择路线偏好和回复展示信息；结构化结果在服务端按保存的表单校验，地点选项映射到保存的真实候选，不再交给模型重新猜测。`HITL_VALIDATION` 保留卡片和凭据，可修正后提交；其他失效凭据需重新发起需求。仍兼容带恢复凭据的普通文本补充。

## 本地启动与测试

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

- 已验证前后端及交通运行包的自动测试、H5/微信小程序构建，以及真实车来了城市、搜索和路线规划接口；自动模型联调使用本地协议替身，没有消耗真实模型额度。
- 模型凭据和微信 AppID 需按运行环境配置；未完成微信开发者工具及真机验收，需要检查实际模型的工具调用兼容性、小程序分块请求和 HTTPS 域名。
- 交通运行包已做兼容依赖更新，`npm audit --omit=dev` 仍报告 Zod 3 的一项高危告警，修复需要跨大版本验证。uni-app 官方精确依赖组合也存在传递依赖审计告警，未强制替换其编译器锁定依赖。当前工程用于开发联调，正式部署前需在兼容升级后重新完成审计与构建验证。
- 未实施账号体系、数据库、多实例共享状态或重启后的任务恢复；人机确认只在同一 Agent 进程内恢复。当前 Agent 已接入城市、搜索和同城公共交通规划；实时到站、未来指定时刻和其他交通方式尚未在聊天流程开放。
