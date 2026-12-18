# Agent 自主决定的人机交互

HITL 优先让用户从真实候选中选择；每个单选和多选控件固定显示 placeholder 为“其他”的输入框，无需 Agent 额外生成其他选项或说明字段。单选的其他内容与候选互斥，多选允许同时补充其他内容，并计入最多四项的限制；无法可靠枚举时仍使用文本输入。

其他内容通过提交中的可选 `custom_values` 字典传递，键对应选择字段，单项最多 160 字符。它与 `values` 中的真实候选值分开保存和恢复，不能冒充上游候选 ID。Agent 校验卡片字段、可见条件、必填和互斥关系；补充的新地点或线路还需实际查询核验。

## 先查询，再消歧

用户已经输入“振华苑去往金湖广场”时，两个地点名称都是有效检索输入。城市缺失可以只问城市；城市补齐后先查询地点，不能因为地址、坐标尚未核验就要求重新填写出发点或所在区。有真实候选时提供选择和“其他”输入，确实无匹配时才补充地址。

Graph 的 `named_route` 提供明确句式中的原始起终点提示，`confirmed_inputs` 在同一次暂停恢复中保留用户确认值及候选地址。它们不生成坐标，也不替代真实查询；用户修改地点时以新输入为准。来自候选描述或用户补充的区位提示会传入对应 `origin_address` / `destination_address`，不能查询时丢弃。

Agent 根据完整上下文识别不确定点：只要拿不准、缺信息、含义不清、证据冲突或需要选择确认，就必须通过结构化 HITL 询问用户，不自行猜测或用普通文字追问结束。服务端仍不提供固定的起终点、日期或偏好表单，字段由 Agent 按本次需要生成。

Agent 不得假定用户所在城市，也不能因地点名称、常见默认或历史习惯猜测城市。城市、起点、终点、同名地点或地址确认等继续任务必需的信息缺失时，必须调用 `request_human_input` 用卡片追问，不能用普通文本提问或自行补默认值。城市字段使用 `text` 让用户直接输入城市名，不把城市做成固定选项；其他能从真实工具结果中枚举候选的信息（如同名地点、地址、路线偏好）优先使用 `single_select` / `multi_select`；确实无法枚举时使用 `text` 并给出清晰的 placeholder 和示例。城市等未确认字段不设置默认值。

## 结构化输出与执行流程

采用 LangChain 工具调用形式的结构化输出：`request_human_input` 的参数由 Pydantic `HumanInputRequest` 提供 JSON Schema，与交通、搜索工具一起交给模型。模型需要交互时选择该工具，信息足够时直接查询或回答。不是从自然语言问句中用正则推测表单，也不要求客户端解析模型散文。

```mermaid
flowchart TD
    ANALYZE[分析 Agent] --> PLAN[规划 Agent]
    ANALYZE -->|需要确认| VALIDATE[校验通用卡片契约]
    PLAN --> DECISION{结构化工具决策}
    DECISION -->|request_human_input| VALIDATE[校验通用卡片契约]
    VALIDATE -->|有效| PAUSE[LangGraph interrupt]
    VALIDATE -->|无效| REPAIR[返回格式问题，Agent 在预算内修正]
    REPAIR --> ORIGINAL[发起问题的原角色]
    ORIGINAL --> VALIDATE
    PAUSE --> UI[分步卡片：一次一项、上一步、下一步]
    UI -->|提交 values| RESUME[校验已保存卡片并恢复]
    RESUME --> ANALYZE
    DECISION -->|业务工具| TOOL[执行交通或搜索查询]
    TOOL -->|需要澄清或参数无效| PLAN
    TOOL -->|结果足够| INTEGRATE[整合 Agent]
    DECISION -->|无需查询| INTEGRATE
    INTEGRATE -->|需补查| PLAN
    INTEGRATE -->|需要确认| VALIDATE
    INTEGRATE --> ANSWER[回答 Agent]
    ANSWER -->|仍有待确认问题| VALIDATE
```

例如需要确认游玩预算与兴趣时，Agent 可输出：

```json
{
  "question": "请确认预算与兴趣，我再安排游玩建议。",
  "card": {
    "title": "确认游玩安排",
    "submit_label": "提交",
    "cancel_label": "取消",
    "fields": [
      {"key":"budget_1","label":"预算","type":"single_select","required":true,"default":"","options":[{"value":"low","label":"经济"},{"value":"medium","label":"适中"},{"value":"high","label":"充足"}]},
      {"key":"pace","label":"节奏","type":"single_select","required":true,"default":"relaxed","options":[{"value":"relaxed","label":"轻松"},{"value":"full","label":"紧凑"}]},
      {"key":"interests","label":"兴趣","type":"multi_select","required":false,"default":[],"options":[{"value":"history","label":"历史"},{"value":"food","label":"美食"}]}
    ]
  }
}
```

上例只是模型输出示例，不是内置模板。字段、标签、必填要求、默认值及选项都按本次需要生成。可以只问一个集合地点，也可以不发卡片；不固定要求预算、偏好或日期。

分析、规划、整合、回答四个 Agent 都遵循这一要求。回答阶段只开放 `request_human_input`，新发现不确定性时返回图的通用校验与暂停节点，不能只输出“请补充”或“未核实”就结束；确认后从分析重新判断需求，清除旧分析和整合摘要，保留工具记录，清空旧路线核验状态。卡片格式错误由发起角色修正。信息已经足够可靠时仍可直接回答，不重复询问已确认且未变化的内容。明确的服务未配置和运行故障仍按运行状态或错误处理，不通过卡片索取密钥，也不让用户为臆测的事实背书。角色分工与交接见 [四 Agent 工作流](AGENT_WORKFLOW.md)。

缺少用户城市时，Agent 用 `request_human_input` 的 `text` 字段让用户输入城市名（例如 placeholder “请输入城市，例如上海”），提交后再用 `list_cities` 或规划工具核对真实支持城市；不得默认城市，也不要把城市做成固定选项。同名地点或地址存在多个真实候选时，优先用 `single_select` 让用户选择，选项值和标签来自工具返回的真实候选。

## 通用协议与校验

- 支持 `text`、`single_select`、`multi_select`；前端沿用逐项填写与动态进度，往返保留值，最后提交，支持取消。
- 点击最终提交或取消后立即隐藏卡片并释放布局空间，不等待 Agent 回复结束；校验失败时恢复同一表单及已填内容，新问题在本轮接收完成后显示新卡片。
- 字段名使用 `[a-z][a-z0-9_]{0,39}`，禁止 `constructor`、`prototype`；字段最多八项，不设业务字段白名单。
- 选项最多八个，多选最多四个；文本、标签和响应体继续受长度限制。不接收任意组件、脚本或额外属性。
- `visible_when` 只能依赖前面已有的单选字段及真实选项，避免循环和不可达步骤。
- 默认值必须匹配声明类型和选项；用户提交值按服务端保存的卡片校验，不能由客户端覆盖结构或加入隐藏字段。
- 卡片格式错误返回 Agent 修正，受到独立的连续规划预算约束；不回退到固定业务表单。工具参数错误同样返回 Agent，由其决定修正、追问或停止。

`input_required` 的 `question` 和 `card` 来自校验后的结构化输出，`fields` 从 `card.fields[].key` 派生，恢复凭据仍由服务端签发。前后端只校验协议、长度和安全边界，不判断业务上“应该问什么”。旧版无卡片事件的文本输入兼容仍保留。

提交继续使用原聊天接口和 `human_input:{"action":"submit","values":{...}}`。恢复后以工具结果返回 `status`、类型保留的 `values` 以及字段标签/选项；同时保留可读用户摘要。Agent 重新判断下一步，不把字段按名称直接塞进路线参数，不固定再次调用上一次工具。

同批出现人机交互和业务调用时，先暂停，其他业务调用不执行；恢复后用未执行说明补齐工具消息配对，让 Agent 重新决定。取消不再调用模型或外部服务。凭据一次性、默认十五分钟过期；表单校验失败不消费凭据，可修正重交。

预算以每次发送或有效的人机补充为一轮：`MAX_TOOL_CALLS=4` 只统计实际执行的业务工具，人机确认、交接、被跳过及参数校验未通过的调用不扣此额度；`MAX_PLANNING_STEPS=12` 分别限制四个角色在一次请求内的调用次数和格式修正，不把正常四阶段调用合计成四次规划。用户补充后刷新各角色、业务的本轮预算并清空已核验地点记录，防止正常的多次确认积累触发限额。真实查询循环仍返回 `TOOL_LIMIT`，角色调用或异常修复循环返回 `PLANNING_LIMIT`；上下文、超时和暂停容量限制继续生效。

## 验证与运行

离线测试覆盖自定义文本/单选/多选、无需 HITL、连续追问、条件项、坏结构修正、提交类型、暂停前副作用、取消、过期和预算。后端可单独运行 `mvn -Dtest=HumanInputContractsTest test`，该纯契约测试不启动 Spring 服务。前端执行 `npm test`、`npm run typecheck` 和构建。

本次调整不自动启动或重启开发服务。运行中的 Agent 若有旧检查点，重启后需重新发起未完成确认；前后端字段协议需配套更新。`scripts/e2e.py` 的本地模型夹具也按显式结构化决策输出卡片；需要时由开发者主动运行该跨服务脚本。

已直接调用当前配置的真实模型，验证它能通过新 Schema 自主输出预算单选和兴趣多选卡片；此验证未启动 HTTP 服务，未调用交通或地图服务。
