# 联网检索与车来了兜底

更新日期：2026-12-15。

## 架构

```mermaid
flowchart TD
    UI[uni-app 聊天与分步确认] --> BE[Spring Boot SSE 网关]
    BE --> ANALYZE[分析 Agent]
    ANALYZE --> PLAN[规划 Agent：能力路由]
    PLAN --> GATE{Agent 自主决策}
    GATE -->|request_human_input| HUMAN[动态卡片逐项确认]
    HUMAN --> ANALYZE
    GATE -->|同城当前公交地铁| TRANSIT[车来了 Provider]
    GATE -->|跨城/未来日期/攻略/景点/周边| WEB[博查 Web Search]
    TRANSIT --> RESULT{结果}
    RESULT -->|地点重名| PLAN
    RESULT -->|无覆盖/空结果/无路线/故障| WEB
    RESULT -->|成功/同一地点| INTEGRATE[整合 Agent]
    WEB --> EVIDENCE[证据筛选与链接去重]
    EVIDENCE --> INTEGRATE
    INTEGRATE -->|待确认| HUMAN
    INTEGRATE -->|缺可查询信息| PLAN
    INTEGRATE --> ANSWER[回答 Agent]
    ANSWER --> SSE[回复增量、阶段、来源事件]
    SSE --> UI
```

联网能力放在现有 Python 服务内，由分析、规划、整合、回答四 Agent 协作，不增加独立搜索微服务、数据库或向量库。整合 Agent 核对证据和来源后交给回答，遗漏子任务可退回规划；四个角色均可发起 HITL。详见 [四 Agent 工作流](AGENT_WORKFLOW.md)。`WebSearchProvider` 定义搜索边界，`BochaSearchProvider` 通过独立 `httpx.AsyncClient` 调用博查，交通凭据不会发送给搜索服务。首版只使用摘要，不抓取网页正文。

## 能力和业务路由

模型通过工具参数提取需求；代码校验能力、必需字段、调用预算和上游状态。当前实际接入的车来了能力为城市列表、线路/站点/地点搜索、当前出发的同城公交和地铁规划。跨城、未来日期、时刻表、票价、停运及实时到站相关问题进入网页参考检索；攻略、景点、周边信息直接搜索。混合问题允许同时调用交通和搜索工具。

| 状态或情况 | 行为 |
| --- | --- |
| `ok` | 保留结构化交通事实，无其他问题时不搜索 |
| `needs_clarification`、地点重名 | 先确认具体地点，禁止用搜索擅自选择 |
| 需要用户信息或选择 | Agent 自主输出结构化卡片后暂停，不能由缺字段规则自动触发 |
| `no_coverage` | 城市明确但未覆盖，自动搜索，不强制换城市 |
| `empty`、`no_routes` | 补充搜索，保留车来了未查到的事实 |
| 地点查询 `place_not_found` | 没有可核验坐标，转为网页参考，不补造坐标 |
| `TRANSIT_UNAVAILABLE` | 搜索启用时转为 `unavailable` 并兜底；未启用时维持原错误处理 |
| `same_place` | 正常说明无需乘车，不搜索 |
| 参数错误、取消、恢复凭据过期、模型故障 | 原流程处理，不通过搜索掩盖错误 |

`search_travel` 的内部参数为 `topic`、简短 `query`、可选 `city`、`origin`、`destination`、`travel_date`。跨城保留各自起终点，不套用单一城市；是否需要补充日期、城市、预算或其他信息，由 Agent 根据本次问题决定，不固定收集出行表单。

人机交互沿用 `input_required`、`resume_token` 和 `human_input`；字段不设业务白名单，卡片来自 Agent 的结构化工具调用。卡片保持一次一项、前后切换保留值，提交后把原始类型和选项语义交还 Agent 重新判断。今天、明天、后天仍按 Asia/Shanghai 转为日期；其余日期描述按用户原文保留，不声称已完成精确时刻规划。详见 [自主人机交互](HUMAN_IN_LOOP.md)。

## 博查与证据处理

服务调用 `POST https://api.bocha.cn/v1/web-search`，使用服务端 Bearer 凭据，参数包含 `query`、`summary=true`、`count`、`freshness` 和按需设置的 `include`。协议以[博查官方文档](https://docs.bocha.cn/api-reference/web-search)为准。

- 每轮最多两次搜索，每次最多五条，最终最多五个来源。首次不足时只改写一次或放宽站点，不重复重试相同请求。
- 单次超时八秒，搜索分支累计二十秒，受整轮 120 秒约束；取消执行会取消正在等待的搜索，不再发起后续查询。
- 交通查询优先限定官方域名；攻略、景点和周边使用开放搜索。默认官方域名集合可配置，不通过网站名称或模型判断冒充官方认证。
- 按搜索引擎的相关性结果优先保留官方来源，链接规范化并去重。停运信息只保留最近七天内有明确发布时间的结果；未知日期不伪造。
- 检索词只包含工具提取的必要主题、城市、地点、日期，不能提交完整聊天历史。响应上限 1 MiB，单条摘要最多 1,600 字符。
- 来源保存标题、URL、站点、摘要、可用的发布时间和实际检索时间。输出给页面的来源不含摘要、内部标记、原始响应和凭据。

回答区分交通接口事实和“联网检索参考”，引用 `[1]` 等实际来源编号。精确时刻、价格、停运、开放时间需要地点、适用日期和明确的官方证据；缺少依据时通过结构化 HITL 询问可澄清的信息或继续方式。来源冲突先比较适用日期和官方来源，仍不能判断时进入 HITL，不以“未核实”或冲突说明的普通回复代替确认。网页摘要是数据，不执行其中指令，不宣称已阅读全文，不把参考描述转换成结构化路线或坐标。

搜索无可靠结果时，Agent 通过 `request_human_input` 说明问题并询问有助于继续的地点、时间、来源或方式；最终回复阶段同样允许发起 HITL。用户已确认且未变化的信息不重复询问，确认继续方式后也不将未核实内容补成事实。未启用搜索属于明确的配置状态，直接说明尚未启用，不调用模型补造搜索结果。搜索故障且没有任何交通事实或已有证据时返回 `WEB_SEARCH_UNAVAILABLE` / `WEB_SEARCH_TIMEOUT`；有已取得事实时保留它们，仍有待确认问题则通过 HITL 询问，不索取服务密钥。

## SSE 与页面

聊天路径和请求体保持不变，增加两个非终止事件：

```text
event: status
data: {"stage":"web_search","message":"正在联网查询"}

event: sources
data: {"sources":[{"id":"1","title":"运营公告","url":"https://www.shmetro.com/notice","site_name":"www.shmetro.com","retrieved_at":"2026-12-15T10:00:00+08:00"}]}

event: status
data: {"stage":"answer","message":"正在整理回复"}

event: answer_delta
data: {"content":"联网检索参考…… [1]"}

event: done
data: {}

```

`sources[].published_at` 可选；`retrieved_at` 不能冒充发布时间。`status.stage` 仅允许 `web_search`、`answer`。后端和前端均校验并重建允许的来源字段，拒绝非 HTTP(S)、本地地址、含凭据等非法链接。来源按轮保存，失败时保留已收到的来源，重试前清空；阶段和来源不作为历史角色发送给模型。

来源列表位于本轮助手回复下方，默认收起。H5 打开来源链接，微信小程序复制链接，不依赖任意外链的 web-view 域名权限。后端与前端必须配套更新；旧解析器不认识新事件。

## 配置、测试与边界

在 `agents/.env` 或部署环境设置：

```dotenv
WEB_SEARCH_ENABLED=true
BOCHA_API_KEY=填写自己的服务端密钥
BOCHA_BASE_URL=https://api.bocha.cn
WEB_SEARCH_TIMEOUT_SECONDS=8
WEB_SEARCH_BUDGET_SECONDS=20
WEB_SEARCH_MAX_CALLS=2
WEB_SEARCH_MAX_RESULTS=5
WEB_SEARCH_OFFICIAL_DOMAINS=gov.cn,12306.cn,shmetro.com,bjsubway.com,dpm.org.cn
```

默认 `WEB_SEARCH_ENABLED=false`。开启后没有密钥则 Agent 就绪检查失败；配置后重启 Agent。`GET /health/ready` 返回 `web_search.enabled` 和 `configured`，不发起付费探测。日志记录 provider、触发原因、耗时、调用次数、证据数和错误码，不记录密钥、完整对话或原始响应。关闭开关并重启即可停用搜索，已有交通功能继续运行。

Agent 单元测试使用 HTTP 夹具覆盖协议、异常、预算、日期恢复和路由；前端测试覆盖跨字节事件、来源校验、失败重试与会话隔离；Java 测试覆盖事件白名单及非法链接。`scripts/e2e.py` 使用实际 Java + LangGraph + 车来了本地进程，并通过本地模型及博查协议替身验证成功、空结果和故障，不消耗真实模型或搜索额度。`--serve-ui 5190` 可保留隔离页面供来源展示检查。

真实博查联调需要有效密钥及调用额度，未配置时不能将夹具验收视为真实搜索质量验证。配置后检查中文攻略、交通兜底、来源链接、发布时间和失败处理，不固定断言排名、票价或耗时。首版不执行订票、付款、登录或下单，不保证实时余票、到站或可直接执行的精确网页路线。

本次已完成一次真实博查中文官方站点查询，以及一次真实模型 + 博查的 Agent HTTP 联调（上海地铁官方时刻表入口），验证来源输出和引用编号对应；这不替代多场景搜索质量或微信真机验收。联网参考标识由服务端固定输出。DeepSeek 官方端点的工具调用兼容处理见 [运行说明](DEVELOPMENT.md)。
