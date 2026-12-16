# 管理后台、登录与会话

管理后台位于 `app/admin`，中文界面使用 Vue 3、TypeScript、Element Plus、Vue Router 和 Pinia。管理接口与普通用户接口共用现有 Java 后端；生产数据存入 MySQL，登录态等短期数据使用 Redis。

## 本地启动

已有本地 MySQL、Redis 时直接复用服务。在 Navicat 或 MySQL 客户端执行：

```sql
CREATE DATABASE IF NOT EXISTS luxiango CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
```

后端从 `backend/.env` 和 `application.yml` 读取配置，进程环境变量优先。填写 `MYSQL_URL`、`MYSQL_USER`、`MYSQL_PASSWORD` 和 Redis 连接参数；Agent 使用相同 Redis 数据库、密码与 `REDIS_NAMESPACE`。本地 HTTP 设置 `COOKIE_SECURE=false`，HTTPS 部署使用 `true`。没有本地服务时，可以配置 `deploy/.env` 后运行 `docker compose --env-file deploy/.env -f deploy/compose.yml up -d`；示例目标版本是 MySQL 8.4、Redis 8。

首次启动设置 `ADMIN_BOOTSTRAP_USERNAME`、`ADMIN_BOOTSTRAP_PASSWORD`。仅在管理员表为空时创建超级管理员，首次登录强制修改密码；没有通用默认密码。普通用户和管理员使用不同账号表及独立登录态。

```powershell
npm --prefix app/admin ci --ignore-scripts
uv sync --project agents --locked
# 独立终端启动；数据库和 Redis 需已就绪。
.\scripts\dev.ps1 backend
.\scripts\dev.ps1 agents
.\scripts\dev.ps1 chelaile
.\scripts\dev.ps1 miniapp
.\scripts\dev.ps1 admin
```

管理端地址为 `http://127.0.0.1:5174/admin/`，H5 地址为 `http://127.0.0.1:5173/`。管理端开发代理可通过 `app/admin/.env` 的 `ADMIN_API_PROXY_TARGET` 修改。前端与 API 使用同源代理，避免跨站 Cookie 依赖。

## 后端分层与权限

代码按 `controller / dto / vo / service / service/impl / mapper / mapper/entity / entity / config / integration` 分层：Controller 负责接口适配；Service 接口与实现组织业务和事务；Mapper 负责数据访问；Entity 对应表，DTO/VO 对应请求和响应。

数据访问使用 **MyBatis-Plus 3.5.19 的 Spring Boot 4 starter**。账号、身份、会话和系统管理使用 `BaseMapper`、`LambdaQueryWrapper`、`LambdaUpdateWrapper`；多表权限查询、聚合报表及批量清理在 Mapper 中使用参数化 SQL。不会从客户端接受 SQL、表名或任意组件路径。Flyway 在启动时应用版本迁移；不要修改已经应用到生产的迁移文件。

RBAC 通过管理员—角色—权限关联实现。页面与按钮有独立权限码，后端每次请求重新检查权限与账号状态。超级管理员管理后台账号和 RBAC；运营人员默认可读用户、聊天内容与统计；审计人员默认可读日志、统计、状态，无聊天正文权限。系统内置角色不可删除，最后一个有效超级管理员不能被停用或解除角色。

管理接口位于 `/api/admin/v1`，普通用户接口位于 `/api/v1`。后台新增接口必须声明 `@Permission`，缺失声明时拒绝访问。密码使用 BCrypt；用户名不区分大小写，须以字母开头，由 4–32 位字母、数字或下划线组成。密码至少 8 字符、UTF-8 最多 72 字节。

H5 与管理端使用不同 Path 的 HttpOnly、SameSite=Strict Cookie。先 `GET .../auth/csrf`，写请求携带响应中的 `csrf_token` 到 `X-CSRF-Token`；登录后更新 CSRF 值。小程序使用后端签发的随机 Bearer Token。管理员空闲 30 分钟、用户 7 天过期。修改密码、重置密码、禁用账号撤销全部相关登录态，后台可结束指定管理员会话。

## 个人小程序作为 H5 扫码登录跳板

无需微信开放平台网站应用；使用本项目小程序的 `WECHAT_APP_ID`、`WECHAT_APP_SECRET` 调用微信接口生成真正的小程序码。发布包中必须包含 **`pages/login/confirm`** 页面。默认 `WECHAT_CODE_ENV=release`、`WECHAT_CODE_CHECK_PATH=true`；体验或开发调试可配置为 `trial` / `develop`，并按微信实际发布状态设置检查开关。

1. H5 获取 CSRF 后 `POST /api/v1/auth/qr`，得到 32 字符 ticket、图片地址和 180 秒有效期。ticket 在 Redis 中绑定发起浏览器的 HttpOnly 随机凭据。
2. 用户扫描小程序码，`scene` 传入 ticket。确认页通过 `wx.login` 建立真实小程序登录态，调用 `/auth/qr/scan`；此时网页只显示“已扫码”。
3. 用户点击“确认是我，允许登录”，小程序使用 Bearer Token 调用 `/auth/qr/confirm`。后端从登录态识别账号，不接受提交 OpenID 来代替鉴权。
4. H5 每两秒 `POST /auth/qr/poll`。只有绑定的浏览器能原子消费已确认 ticket，并获取网站 Cookie 登录态。重复消费不会再次签发登录态。
5. 支持小程序取消、网页刷新登录码及到期失效。确认后返回的 `user.csrf_token` 替换网站原 CSRF 值。

真机验收需要有效小程序 AppID/AppSecret、已发布或体验版本、微信 request 合法 HTTPS 域名；协议替身测试不会证明真实微信账号资质和接口额度。开发者工具可使用启动页 `pages/login/confirm`、启动参数 `scene=<ticket>` 验证页面行为。

账号密码登录仍可使用。微信用户在“我的账号”设置用户名密码，或验证已有 H5 账号后绑定。绑定已有账号时，事务合并双方会话并撤销双方旧登录态；已有其他微信身份、目标被停用、目标待改密或任一账号正在生成回复时拒绝绑定。首版不提供微信解绑或两个密码账号之间的合并。

## 聊天接口与记录

两端都必须登录。先创建会话，再调用原有流式路径：

```json
{
  "conversation_id": "会话 UUID",
  "client_message_id": "逻辑消息 UUID",
  "client_request_id": "本次执行 UUID",
  "message": "上海从人民广场到虹桥火车站"
}
```

`client_message_id` 在失败重试时保持不变，`client_request_id` 每次主动执行更换。相同用户的重复请求 ID 返回 409，不再次调用模型；只能重试最后一条失败、中断或超时消息。同一会话同时只执行一轮。

客户端旧 `messages` 字段可被接收，但不会进入模型上下文；后端依据用户和会话从 MySQL 组装完成及等待确认的轮次，继续执行既有上下文限制，超限时要求新建会话。公开 SSE 事件契约不变。正文有界聚合，每秒最多保存一次增量，结束时保存最终结果；断线和异常保留已接收内容。重启后，超过三分钟仍标记执行中的请求被收敛为中断。

会话详情保存路线、来源、确认卡片与用户提交结果。后台不会看到恢复令牌；原用户可从自己的会话详情拿到仍有效的短期凭据。确认状态继续保存在单 Agent 内存中，默认 15 分钟有效，Agent 重启后不能恢复。

Agent 用量通过内部请求 ID 写入 24 小时 Redis 快照，后端每五秒幂等写库，不进入公开 SSE。展示供应商已报告 Token 与实际搜索次数，不估算计费；未报告 Token 为 `null`，部分报告通过 `usage_partial` 标记。超过 24 小时未收到快照标记 `unreported`。

聊天消息和请求明细按创建时间保留 90 天，审计日志保留 180 天，每天上海时区 04:00 分批清理。用户主动删除会话立即清除正文、路线和卡片，无正文的请求元数据保留到原到期时间。聊天详情读取、删除及管理操作会记审计，日志不保存密码、令牌或请求正文。

## 验证与部署

```powershell
.\scripts\check.ps1
# 使用本地配置，在独立临时 MySQL 数据库和 Redis 前缀运行真实集成测试。
$env:RUN_INFRA_TESTS='true'
mvn -f backend/pom.xml test
```

集成测试需 MySQL 账号具备建库和删库权限；数据库名为随机 `luxiango_test_<uuid>`，Redis 使用同名独立前缀，不执行 FLUSHDB。清理仅针对该次测试创建的资源。外部模型与微信使用本地协议替身。当前兼容测试也覆盖本机 MySQL 8.0 与旧版 Redis。

生产构建使用 `npm --prefix app/admin run build`。将构建目录部署为 `/var/www/luxiango/admin/`，Nginx 示例支持 `/admin/` SPA 回退和 `/api/` 代理，聊天路径继续关闭缓冲。MySQL 和 Redis 不暴露公网，正式 HTTPS 设置 `COOKIE_SECURE=true`。PM2 使用运行环境中的数据库、Redis 和微信配置；Agent 与后端 Redis 连接及前缀须一致。


## 用量未入库排查

若请求明细长时间为“待回传”，先查看“服务状态 → AI Agent → 用量回传”。此检查对比两端 Redis 的主机、端口、数据库编号和命名空间指纹，并检查 Agent 的 Redis 连通性，不暴露密码或地址。两端都必须明确配置相同的 `REDIS_DATABASE` 与 `REDIS_NAMESPACE`；例如后端使用 6 号库时，`agents/.env` 也需设置 `REDIS_DATABASE=6`。修改后重启 Agent，通常在请求结束后五秒内入库。Agent 旧进程会提示重启更新。已有真实快照可以按请求 ID 迁入正确数据库后由后端幂等补录，不应使用估算值填补缺失统计。
