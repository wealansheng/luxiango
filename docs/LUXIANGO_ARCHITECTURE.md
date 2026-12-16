# Luxiango 首版聊天架构设计

> 状态：已实现聊天、路线规划、分步确认、腾讯地图兜底、独立回复检查、管理后台、账号与持久化会话；联网搜索已移除。
> 更新日期：2026-12-16。  
> 首版目标：打通小程序聊天、后端 SSE 转发、Agent 编排和车来了服务调用。

## 1. 首版范围

首版只交付一个可用的聊天闭环：用户在微信小程序发送文本，后端调用 Agent，Agent 按需查询车来了服务，再通过 SSE 逐步返回文本回复。

| 项目 | 首版职责 | 交付标准 |
| --- | --- | --- |
| `app/miniapp/` | uni-app 聊天页面，展示、发送和接收消息 | 展示用户及助手消息，逐步追加回复，显示发送中及失败状态 |
| `backend/` | Spring Boot 对外接口 | 接收聊天上下文，调用 Agent，输出统一 SSE 事件 |
| `agents/` | Python、LangChain / LangGraph 编排 | 理解消息、按需调用交通工具、生成回复并输出业务事件 |
| `chelaile-api-server/` | 独立交通 HTTP 服务 | 能单独启动，提供实际版本支持的接口，并被 Agent 成功调用 |

当前账号、会话历史与请求明细已由后端持久化到 MySQL，页面仍以本轮请求和历史上下文参与对话。路线规划的人机确认使用 Agent 内存检查点，刷新、关闭页面或服务重启后允许丢失。

## 2. 总体架构与技术边界

```mermaid
flowchart LR
    MINI[app/miniapp 聊天页面] -->|HTTPS POST 聊天请求| EDGE[Nginx]
    EDGE --> BACKEND[backend /api/v1/chat/stream]
    BACKEND -->|内部 HTTP POST| AGENT[agents /internal/v1/chat/stream]
    AGENT --> GRAPH[LangGraph 编排]
    GRAPH --> LLM[LangChain 与聊天模型]
    GRAPH -->|按需调用工具| TRANSIT[chelaile-api-server]
    TRANSIT --> UPSTREAM[车来了上游]
    GRAPH -->|规划无地点/覆盖/路线或故障| MAP[可选腾讯地图 WebService]
    MAP --> GRAPH
    GRAPH -->|无覆盖/空结果/故障| MAP[腾讯地图公交规划]
    EVIDENCE --> GRAPH
    AGENT -. SSE 业务事件 .-> BACKEND
    BACKEND -. SSE .-> EDGE
    EDGE -. SSE .-> MINI
```

- 小程序使用 uni-app、Vue 3、TypeScript，通过后端完成聊天交互。
- 后端使用 Java、Spring Boot，负责参数校验、Agent 调用和 SSE 响应，不重复实现模型编排。
- Agent 使用 Python、FastAPI、LangChain、LangGraph，负责本轮对话处理和交通工具调用。
- Agent 通过独立 HTTP 客户端适配车来了和腾讯地图；小程序不直接访问模型、Agent 或交通服务。见 [腾讯地图接入](TENCENT_MAP.md)。
- 每个后端服务运行一个实例，普通请求使用请求内状态，人机确认使用单进程内存检查点，不引入独立任务队列或 MCP 中间层。
- 框架和运行时的具体版本已记录在 [运行与部署](DEVELOPMENT.md)，依赖锁文件随各工程保存。

## 3. 目标目录

以下为当前工程的主要结构；依赖锁文件和测试目录随各工程维护，启动步骤见根目录 README。

```text
luxiango/
├── app/
│   ├── miniapp/                       # uni-app H5 / 微信小程序聊天端
│   │   ├── package.json
│   │   └── src/
│   │       ├── pages/chat/            # 聊天页面
│   │       ├── pages/login/           # 登录与扫码确认
│   │       ├── pages/history/         # 历史会话
│   │       ├── pages/account/         # 账号与密码绑定
│   │       ├── api/                   # 聊天请求、会话与 SSE 解析
│   │       ├── platform/              # 微信小程序分块请求适配
│   │       ├── types/                 # 消息和事件类型
│   │       ├── pages.json
│   │       └── manifest.json
│   └── admin/                         # Vue 3 + Element Plus 管理后台
│       └── src/
│           ├── views/                 # 概览、会话、用量、服务状态、系统管理
│           ├── components/            # 用量明细、工具调用日志
│           └── access.ts / system.ts  # RBAC 菜单与系统表单
├── backend/
│   ├── pom.xml
│   ├── .env.example
│   └── src/main/
│       ├── java/com/luxiango/
│       │   ├── chat/                  # SSE 事件契约与白名单重建
│       │   ├── controller/            # 公开接口、管理接口、登录与健康检查
│       │   ├── service/ + service/impl/ # 业务服务与事务
│       │   ├── mapper/ + mapper/entity/ # MyBatis-Plus 与参数化 SQL
│       │   ├── integration/           # Agent、微信 HTTP 客户端
│       │   ├── config/                # 配置、定时任务与安全设置
│       │   └── common/                # 通用工具、用量与状态契约
│       └── resources/
│           ├── application.yml
│           └── db/migration/          # Flyway V1–V5 迁移
├── agents/
│   ├── pyproject.toml
│   ├── .env.example
│   └── src/luxiango_agents/
│       ├── main.py
│       ├── config.py
<<<<<<< HEAD
│       ├── events.py                 # 对外业务事件
│       ├── stage_agents.py           # 四 Agent 与结构化交接契约
│       ├── graph/                    # 状态、节点与编排
│       ├── tools/                    # 交通查询工具
│       ├── providers/                # 车来了与博查 HTTP 适配
│       └── prompts/                  # 公共规则与四个角色独立提示词
├── chelaile-api-server/               # 按实际来源引入的服务或运行包
├── deploy/                           # 配置模板、Nginx 和 PM2 启动说明
├── scripts/                          # 本地启动、检查和跨服务联调
└── docs/
    └── LUXIANGO_ARCHITECTURE.md
=======
│       ├── events.py                  # 对外业务事件
│       ├── usage.py / usage_reporter.py # 用量统计与 Redis 回传
│       ├── tool_log.py                # 工具调用日志收集
│       ├── route_event.py             # 路线事件公开字段
│       ├── graph/                     # 状态、节点、人工确认与回复审核
│       ├── tools/                     # 城市、搜索、规划与人工输入工具
│       ├── providers/                 # 车来了与腾讯地图 HTTP 适配
│       └── prompts/                   # 系统、回答与审核提示词
├── chelaile-api-server/               # 按实际来源引入的 v2.0.0 运行包
├── deploy/                            # 配置模板、Nginx、PM2 与 compose
├── scripts/                           # 本地启动、检查、e2e 与隔离存储
└── docs/                              # 架构、运行、后台、交互与地图说明
>>>>>>> dev
```

各工程独立维护依赖及锁定方式。交通服务采用已导入的 v2.0.0 运行包，启动入口为 `dist/api/server.js`。

## 4. 聊天交互与 Agent 编排

### 4.1 小程序交互

聊天页面展示消息列表、文本输入和发送按钮。提交时立即展示用户消息，为助手创建回复占位并进入发送中状态；收到文本增量后追加到同一条助手消息。

同一页面同一时间只允许一轮请求，发送中禁用再次提交。收到完成事件后恢复输入；收到错误、发生超时或连接意外关闭后，保留已有消息和部分回复，展示失败提示并恢复输入。

当前登录用户的历史会话保存在 MySQL，页面刷新或重新打开会话时通过会话详情恢复已保存轮次和仍有效的确认卡片。客户端旧 `messages` 字段可被接收，但不会进入模型上下文；后续上下文由后端依据 MySQL 中已完成和等待确认的轮次组装，系统提示词、工具消息和模型配置由服务端管理，不接受客户端提供的对应角色或配置。

失败的一轮保留在界面，但不加入后续模型历史。用户主动重试时使用同一 `client_message_id` 和新 `client_request_id`，后端复用最后一条失败轮次并重新请求 Agent；不自动重发，也不保证上游查询只执行一次。

### 4.2 Agent 工作流

```mermaid
flowchart TD
    START[接收历史与本轮输入] --> UNDERSTAND[分析 Agent：结构化需求]
    UNDERSTAND --> PLAN[规划 Agent：工具决策]
    UNDERSTAND -->|需要确认| ASK[校验动态卡片并 interrupt]
    PLAN -->|request_human_input| ASK
    ASK --> WAIT[返回 input_required 和 done]
    WAIT -->|用户补充信息与 resume_token| RESUME[Command resume 恢复]
    RESUME --> UNDERSTAND
    PLAN -->|业务查询| CAPABILITY{能力路由}
    PLAN -->|无需查询| INTEGRATE[整合 Agent：核对依据]
    CAPABILITY -->|同城当前公交地铁| TOOL[调用车来了工具]
    CAPABILITY -->|当前同城规划| MAP[腾讯地图兜底与回复检查]
    TOOL --> RESULT{调用结果}
<<<<<<< HEAD
    RESULT -->|成功| INTEGRATE
    RESULT -->|地点需确认或参数无效| PLAN
    RESULT -->|无覆盖/空结果/故障且搜索启用| WEB
    RESULT -->|错误且无法兜底| FAILURE[输出错误事件]
    WEB --> INTEGRATE
    INTEGRATE -->|需要确认| ASK
    INTEGRATE -->|缺少可查询子任务| PLAN
    INTEGRATE -->|依据充分| ANSWER[回答 Agent：流式回复]
    ANSWER -->|仍有不确定或缺失信息| ASK
    ANSWER --> STREAM[输出回复增量与完成事件]
```

LangChain 负责模型调用和工具封装，LangGraph 编排分析、规划、整合、回答四个实际模型节点。四个 Agent 使用独立提示词与工具权限，当前共享模型配置；分析和整合通过 Pydantic 校验后的结构化数据交接，只有规划执行交通/搜索，只有回答输出正文。整合可将遗漏子任务退回规划，交接格式错误由原角色修正。详见 [四 Agent 工作流](AGENT_WORKFLOW.md)。

四个 Agent 均根据上下文自主判断不确定点；只要拿不准、缺少信息、存在歧义或需要用户选择，就必须以 `request_human_input` 的 JSON Schema 结构化输出问题和卡片，图验证后通过 `interrupt()` 和 `InMemorySaver` 暂停，不以普通文字追问代替卡片。不重复询问已确认且未变化的信息。不存在固定起终点、日期或偏好表单；参数错误先返回模型修正，不自动弹卡片。普通请求完成后清理检查点。
=======
    RESULT -->|成功| ANSWER
    RESULT -->|地点需确认或参数无效| UNDERSTAND
    RESULT -->|规划无站点/无覆盖/无路线/故障| MAP[可选腾讯地图解析与规划]
    MAP -->|地点需确认| UNDERSTAND
    MAP -->|成功| ANSWER
    MAP -->|失败、空结果或额度不足| STOP[明确无法核实并结束]
    RESULT -->|错误且无法兜底| FAILURE[输出错误事件]
    ANSWER --> STREAM[输出回复增量与完成事件]
```

LangChain 负责模型调用和工具封装，LangGraph 负责节点、条件分支和调用次数限制。Agent 自主决定是否需要人机交互，以 `request_human_input` 的 JSON Schema 结构化输出问题和卡片，图验证后通过 `interrupt()` 和 `InMemorySaver` 暂停。不存在固定起终点、日期或偏好表单；缺少继续任务必需的信息（城市、起点、终点、同名地点或地址确认等）时，Agent 必须用卡片追问，不得假定城市或用普通正文追问。城市字段使用 `text` 让用户输入城市名；其他可枚举候选优先使用 `single_select` / `multi_select`。参数错误先返回模型修正，不自动弹卡片；普通请求完成后清理检查点。
>>>>>>> dev

用户下一轮通过原聊天接口提交文本或 `human_input.values`，并携带 `resume_token`，通过 `Command(resume=...)` 恢复原线程。结构化值连同卡片标签和选项交还 Agent，由它决定继续追问、调用业务工具或回答，不按字段名称自动合并路线参数。暂停节点重放前不执行外部查询。

页面卡片每次只显示一项文本、单选或多选，展示动态进度并保留上一步、下一步、取消和最终提交。字段键、标签、顺序、必填项、默认值与选项来自 Agent；条件项随可见性变化调整总步数。前后端只校验通用结构和保存的选项，不限定业务字段。详见 [自主人机交互](HUMAN_IN_LOOP.md)。

恢复凭据由服务端随机生成、每次使用后失效，不向客户端暴露内部线程 ID。暂停默认 15 分钟过期、最多 128 个，过期状态在后续请求时清理；取消、失败及完成后清理对应图线程。服务重启后未完成确认失效，页面需重新发送需求。不引入独立恢复端点或持久化数据库。

交通工具只开放已验证的能力，参数、字段归一化和必要校验由代码负责。交通事实来自工具返回值；工具失败或能力不支持时明确说明，不能由模型编造查询结果。超出服务能力的请求可以通过正常文本解释边界。

路线规划无站点或地点、无覆盖、无路线或交通故障时，自动使用已启用的腾讯地图公交规划。地点不明确时先确认，唯一坐标核验后调用公交换乘接口。最终回复通过独立检查子 Agent 后才发送，不推荐缺乏实际路线依据的方案。详见 [腾讯地图接入](TENCENT_MAP.md)。

## 5. 最小聊天接口

### 5.1 小程序到后端

`POST /api/v1/chat/stream`

请求使用 `Content-Type: application/json`，并声明 `Accept: text/event-stream`。请求示例：

```json
{
  "messages": [
    { "role": "user", "content": "我想查公交信息" },
    { "role": "assistant", "content": "请告诉我城市和要查询的线路或站点。" }
  ],
  "message": "上海，帮我查询人民广场附近的公交站"
}
```

`messages` 为兼容旧客户端的已完成历史字段，当前后端以 MySQL 会话历史为准并在服务端组装模型上下文，不再依赖客户端传入的历史；`message` 为非空的本轮用户输入，不在历史中重复放入。请求还需携带 `conversation_id`、`client_message_id` 和 `client_request_id` 三个 UUID，用于会话归属、幂等和重试。

收到 `input_required` 后，下一轮补充信息使用同一接口，增加该事件返回的 `resume_token`。恢复以服务端检查点中的原对话为准，不重复拼接客户端提交的历史。例如：

```json
{
  "messages": [],
  "message": "人民广场出发",
  "resume_token": "0123456789012345678901234567890123456789012"
}
```

示例凭据只表示格式，真实值必须来自服务端。未知、过期、重启前或已使用的凭据返回 `HITL_EXPIRED` 错误；发送“取消”可结束正在等待的信息确认。

卡片最终提交也使用同一接口，附加 `human_input` 和 `resume_token`。`message` 保留可读摘要，`values` 保留原始类型。以下仅为 Agent 已生成起点、偏好及展示选项时的提交示例，不代表固定表单：

```json
{
  "messages": [],
  "message": "起点：人民广场；路线偏好：少步行；希望展示的信息：预计耗时、换乘信息",
  "resume_token": "0123456789012345678901234567890123456789012",
  "human_input": {
    "action": "submit",
    "values": {
      "origin": "人民广场",
      "preference": "less_walking",
      "display_options": ["duration", "transfers"]
    }
  }
}
```

取消使用 `"human_input":{"action":"cancel","values":{}}`，不执行模型或交通查询。文本值会去除首尾空白；隐藏字段不提交，单选和多选只能使用服务端提供的选项值。表单业务校验失败返回 `HITL_VALIDATION`，保留原恢复凭据和卡片供修正后提交，不消费暂停状态；成功恢复后凭据失效。

后端校验请求大小、历史长度和内容格式，Agent 校验模型可接受的上下文预算。超过限制时明确返回错误，不静默截断历史。后端使用 `conversation_id`、`client_message_id`、`client_request_id` 三个 UUID，将会话、轮次、请求和用量持久化到 MySQL，并使用会话锁拒绝并发执行；人机确认的图检查点仍保存在 Agent 单进程内存中，重启后失效。

成功响应使用 HTTP 200 和 `Content-Type: text/event-stream`，按第 6 节逐步发送事件。请求校验失败等流开始前的错误使用相应 HTTP 状态和 JSON：

```json
{
  "code": "INVALID_REQUEST",
  "message": "消息内容不能为空"
}
```

状态约定：参数或上下文超限为 400，请求体过大为 413，内部服务异常为 502，等待内部服务超时为 504。内部接口另使用 401/403 表示内部凭据错误，不向小程序透出内部凭据。

### 5.2 后端到 Agent

`POST /internal/v1/chat/stream`

该接口只开放给后端，请求体沿用上述 `messages`、`message` 及可选的 `resume_token`、`human_input`，通过服务端配置的内部凭据鉴权。Agent 使用同一套 SSE 业务事件输出回答；后端校验并转发事件，将内部错误映射为对外可读的错误。后端在确认 Agent 接受请求后再提交对外 SSE 响应头，以便将 Agent 的参数或上下文校验错误映射为流开始前的 HTTP 错误。

后端不将 LangGraph 原始事件、完整图状态、工具原始响应或模型推理过程直接透传给客户端。服务间使用独立凭据，模型密钥和车来了 API Key 各自配置，不使用客户端参数代替。

## 6. SSE 事件与连接处理

### 6.1 事件约定

| 事件 | `data` 字段 | 行为 |
| --- | --- | --- |
| `answer_delta` | `{"content":"文本片段"}` | 追加到本轮助手回复，允许重复出现 |
| `status` | `stage`、`message` | 显示路线核验或整理回复阶段，不追加正文或结束流 |
| `route` | 已核验起终点、偏好、耗时、步行距离、换乘与线路摘要 | 展示路线卡片及平台地图入口，不追加正文或结束流，不含密钥和供应商字段 |
| `input_required` | `question`、`fields`、`resume_token`、`card` | Agent 请求交互，`fields` 从卡片键派生，最多八个自定义安全字段，`card.fields` 为有序控件；兼容旧事件无卡片格式 |
| `tool_log` | 仅内部 Agent→后端事件 | 记录单次工具调用的名称、参数、结果摘要、状态、错误码、耗时和开始时间；后端写入当前轮次的 `artifacts.tool_logs` 供管理后台会话记录查看，不转发给公开聊天流 |
| `done` | `{}` | 本轮成功结束，关闭流 |
| `error` | `{"code":"错误码","message":"可读说明"}` | 本轮失败，保留已有文本并关闭流 |

以下为一次普通聊天的正常响应示例，每个事件以一个空行结束：

```text
event: answer_delta
data: {"content":"你好！"}

event: answer_delta
data: {"content":"你想查询什么交通信息？"}

event: done
data: {}

```

流开始后的失败示例：

```text
event: error
data: {"code":"TRANSIT_UNAVAILABLE","message":"交通服务暂时不可用，请稍后重试。"}

```

`done` 和 `error` 为互斥终止事件，每轮只发送一个。交通查询失败自动尝试腾讯地图；模型或连接异常按错误流程处理。整轮超时为 `TIMEOUT`；地图配额不足在终端记录错误码并向用户说明无法继续规划。

等待用户输入时先用 `answer_delta` 展示问题，再发送 `input_required`，最后发送 `done` 结束本次连接并释放执行额度。这里的 `done` 表示本次 HTTP 输出结束，图仍在内存中等待确认。页面保存恢复凭据并提示补充字段；只有 `done` 和 `error` 是流终止事件，`input_required` 本身不关闭接收。

`card` 包含 `title`、`submit_label`、`cancel_label` 和有序 `fields`。控件共有三种类型：

| `type` | 值类型 | 控件属性 |
| --- | --- | --- |
| `text` | 字符串 | `key`、`label`、`required`、`placeholder`、`max_length`、`default` |
| `single_select` | 字符串 | 公共属性及 `options: [{value,label,description?}]`、`default` |
| `multi_select` | 字符串数组 | 公共属性及 `options`、数组 `default` |

公共属性为 `key`、`label`、`required`。可选 `visible_when:{"field":"origin_choice","value":"custom"}` 表示仅当关联选项匹配时展示该项。城市字段由 Agent 生成为 `text` 输入，不固定为城市选项；同名地点和地址等真实候选优先使用 `single_select`，多条偏好可用 `multi_select`。页面只渲染已支持控件，不执行服务端传来的脚本或任意组件。后端只转发允许的卡片属性，不暴露候选内部元数据和图状态；旧事件没有 `card` 时，页面根据缺失字段生成文本输入步骤。

### 6.2 小程序接收

微信小程序使用分块请求适配 SSE，不依赖浏览器 `EventSource`。建立工程时验证目标基础库和 uni-app 编译产物的分块能力，必要时在 `platform/` 中封装微信原生请求接口。

解析器必须增量处理 UTF-8 字节和 SSE 文本，覆盖中文字符跨块、一个事件拆成多个块、多个事件合并为一个块，以及 LF/CRLF 行结束符。以空行确定事件边界；忽略注释心跳，完整解析事件后再追加内容。

客户端按响应状态和内容类型区分 SSE 与流开始前的 JSON 错误。网络关闭时若未收到终止事件，按回复中断处理，不能把部分回复标记为成功。格式错误同样结束接收并提示失败。

### 6.3 服务端与代理

- 后端和 Agent 及时刷新事件，Nginx 对聊天路径关闭响应缓冲及会延迟输出的压缩，响应设置 `Cache-Control: no-cache`。
- 长时间无业务事件时由后端输出 SSE 注释心跳，例如 `: ping` 加空行；心跳间隔小于代理空闲超时，客户端不将其展示为消息。
- 配置上游连接超时、空闲超时和单轮总时长；心跳不延长单轮总时长。代理等待时间应覆盖服务端允许的正常输出间隔。
- 小程序离开页面时关闭请求；后端发现客户端断开后关闭 Agent 连接，Agent 尽力停止本轮模型及工具调用并释放资源。
- 连接关闭不承诺立即停止已经发出的上游 HTTP 请求。首版不在后台持久化执行，不补发事件，不自动重连或自动重试整轮聊天。

## 7. 车来了服务接入要求

`chelaile-api-server` 需要作为独立服务实际交付，不能仅有目录或说明。接入时记录服务来源、版本或提交标识、启动入口、依赖安装方式、监听地址，以及被 Agent 使用的真实接口、参数、响应样例和鉴权方式。

当前仓库已导入 v2.0.0 编译运行包和城市数据，来源及校验值见 [接入记录](CHELAILE_INTEGRATION.md)。Agent 已接入 `/v1/cities`、`/v1/search` 和 `/v1/transit/plan`；交通服务自身提供的其他接口不等于聊天流程已开放相应能力。

首版交付必须满足：

1. 按实际版本说明安装并独立启动服务，能检查进程与 HTTP 可访问性。
2. 至少选定并验证一个该版本支持的交通查询能力，记录真实请求和响应。
3. Agent 的 ChelaileProvider 通过配置地址完成该查询，处理超时、非成功状态和缺失字段。
4. 对需要的城市、线路或站点 ID，以及坐标系和单位，按实际接口契约校验，不让模型自行生成标识或猜测语义。
5. 在小程序发起对应问题时，能看到基于真实工具结果生成的文本回复；服务不可用时能收到明确错误。

聊天当前支持城市查询、线路/站点/地点搜索，以及当前出发的同城公交和地铁规划。规划工具自动解析城市与起终点，核验搜索结果的 GCJ-02 坐标；同名地点通过聊天让用户确认。支持推荐、少换乘、少步行，以及在已返回候选中按耗时排序，回复给出线路、上下车站、换乘、预计耗时和步行距离。未来指定时刻及实时到站仍未接入。

跨城、未来时刻、时刻表、票价、攻略等未接入能力明确告知无法核实，不提供网页检索或实时保证。

## 8. 配置、健康检查与最小启动

### 8.1 必要配置

| 归属 | 配置 | 用途 |
| --- | --- | --- |
| 小程序/H5 | `VITE_API_BASE_URL` | 后端 HTTPS 地址，不含服务密钥；H5 开发留空走 Vite 代理 |
| 管理端 | `ADMIN_API_PROXY_TARGET`（仅开发） | 本地 Vite 代理目标；生产使用同源 `/api/` |
| 后端 | `AGENT_BASE_URL`、`AGENT_API_TOKEN` | Agent 内部地址与凭据 |
| Agent | `AGENT_API_TOKEN` | 校验内部调用 |
| Agent | `MODEL_BASE_URL`、`MODEL_NAME`、`MODEL_API_KEY` | 模型服务配置 |
| Agent | `CHELAILE_BASE_URL`、`CHELAILE_API_KEY` | 交通服务地址与实际版本要求的凭据 |
| Agent | `TENCENT_MAP_ENABLED`、`TENCENT_MAP_KEY`、`TENCENT_MAP_TIMEOUT_SECONDS`、`TENCENT_MAP_BUDGET_SECONDS` | 可选腾讯地图规划兜底 |
| 后端、Agent | `REDIS_HOST`、`REDIS_PORT`、`REDIS_PASSWORD`、`REDIS_DATABASE`、`REDIS_NAMESPACE` | 登录态、会话锁、确认数据索引和用量快照 |
| 后端 | `MYSQL_URL`、`MYSQL_USER`、`MYSQL_PASSWORD` | 账号、会话、轮次、请求和用量持久化 |
| 后端、Agent | 请求大小、上下文、超时及并发限制 | 限制资源消耗 |
| Agent | 单轮工具调用次数和模型输出上限 | 防止无限调用或无界生成 |

实际参数名在工程配置中固定。上下文超限时拒绝请求；执行中达到工具次数或时间上限时输出错误并终止，不无限循环。模型配置和服务密钥仅在服务端加载；交通服务自身配置按其版本说明提供。

后端与 Agent 约定提供 `GET /health/live` 和 `GET /health/ready`。存活检查只反映进程能否响应；就绪检查确认必要配置和本地调用组件已初始化，不在每次探测时发起付费模型调用或交通上游查询。Agent 的就绪响应同时提供 `tencent_map` 的启用、配置与最近 15 分钟实际调用状态（`ok`、`unavailable`、`quota_exceeded`、`not_checked`、`disabled`、`not_configured`，按 `place_search`/`transit` 分端点）以及用量回传存储指纹；服务未完全就绪时也返回地图状态。后端“服务状态”只读取这些快照，不触发新的地图请求。交通服务的健康检查路径以实际版本为准，没有健康接口时使用进程检查及指定 HTTP 请求验证。

### 8.2 最小启动顺序

1. 引入并配置车来了服务，按其版本启动说明运行，验证选定交通接口。
2. 配置 Agent 的模型、交通服务和内部凭据，启动 FastAPI 服务，检查健康接口及内部聊天接口。
3. 配置后端的 Agent 地址与匹配凭据，启动 Spring Boot 服务，验证对外接口能连续输出 SSE。
4. 本地联调时将小程序指向后端；部署时通过 Nginx 提供 HTTPS，配置小程序请求域名并验证流式响应。
5. 编译小程序，在微信开发者工具和真机分别验证聊天、分块接收与异常提示。

部署可沿用 Linux、Nginx、PM2：PM2 管理后端、Agent 和交通服务各一个进程，设置工作目录和实际启动入口；配置加载方式要明确。当前实现使用 MySQL 保存账号、会话、请求与用量，使用 Redis 保存登录态、会话锁和用量快照，部署前需提供两者。

终端只保留必要的运维诊断日志（请求标识、耗时、错误分类、上游状态码等），不输出密钥或完整聊天内容；用量快照通过 Redis 写入请求记录，工具调用日志写入会话轮次的 `artifacts.tool_logs` 供管理后台按权限查看。请求标识用于排查单轮链路，不提供恢复或消息补发能力。

## 9. 验收场景

以下为当前实现的验收场景。自动测试和跨服务联调使用本地模型协议替身；真实模型、腾讯地图 Key 和微信真机仍需配置后验收，具体记录见 [运行与部署](DEVELOPMENT.md)。

| 场景 | 预期结果 |
| --- | --- |
| 普通聊天 | 用户消息立即展示，助手文本逐步追加，收到 `done` 后恢复输入 |
| 多轮追问 | Agent 根据页面提交的历史理解上一轮问题；缺少信息时能追问，下一轮可继续 |
| 交通工具调用 | 对接入记录中的真实能力，Agent 成功调用车来了服务并基于结果回复 |
| 路线规划与追问 | 城市和起终点齐全时查询真实路线；信息缺失或同名地点时追问，补充后继续，修改偏好时重新规划 |
| 流式分块 | 中文跨块、事件拆分与合并、心跳和不同换行符均能正确处理，无乱码或重复追加 |
| 连续点击发送 | 发送中不创建第二轮请求 |
| 参数或上下文超限 | 流开始前收到对应 HTTP 错误及可读说明 |
| 交通或模型服务异常 | 流开始前返回 HTTP 错误；流开始后发送 `error`，保留部分文本并恢复输入 |
| 连接中断或超时 | 未收到终止事件时显示回复中断，不自动重发；用户可以主动重试 |
| 页面刷新或服务重启 | 登录用户刷新或重新打开会话可从 MySQL 恢复已保存历史；进行中的回复不恢复，Agent 重启后未完成的人机确认失效，可重新发起 |

## 10. 后续能力

管理后台、账号体系、历史持久化、用量与工具调用日志、腾讯地图调用统计已经实现。后续可按需求增加收藏、页内地图路线绘制、微信导航插件、多实例共享人机确认状态、任务恢复、运营配置，以及实时到站和未来时刻查询；当前已提供基础路线卡片与跨端地图入口。
