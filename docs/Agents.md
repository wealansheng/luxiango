# LangGraph 状态图设计与实现

本文说明路享 Go 的 Agent 状态图如何设计，覆盖状态、节点、边、条件路由、多轮澄清、失败处理、checkpoint、持久化和并发。内容以当前源码为准；标记为“扩展建议”的部分尚未实现。项目在 [agents/pyproject.toml](../agents/pyproject.toml) 中固定使用 `langgraph==1.2.14`，升级时需重新核对 API 与恢复语义。

## 1. 设计边界与代码入口

把需求判断交给模型，把状态流转、参数校验、工具权限、暂停恢复和预算控制交给图。节点只返回状态更新；路由函数根据已经校验的状态选择下一节点。模型不能通过文本指定任意节点、执行未注册工具或直接发布未经核实的路线。

| 入口 | 负责内容 |
| --- | --- |
| [graph/__init__.py](../agents/src/luxiango_agents/graph/__init__.py) | `State`、九个图节点、边、编译与流式运行 |
| [stage_agents.py](../agents/src/luxiango_agents/stage_agents.py) | 四个模型角色、工具权限与结构化交接契约 |
| [graph/human.py](../agents/src/luxiango_agents/graph/human.py) | 暂停凭据、提交校验、过期清理 |
| [graph/clarification.py](../agents/src/luxiango_agents/graph/clarification.py) | 卡片整理、已确认信息与地点提示 |
| [graph/review.py](../agents/src/luxiango_agents/graph/review.py) | 路线有效性与回复审核 |
| [providers/transit.py](../agents/src/luxiango_agents/providers/transit.py) | 交通查询与地图兜底组合 |
| [main.py](../agents/src/luxiango_agents/main.py) | HTTP/SSE、并发准入、超时、断线取消 |
| [config.py](../agents/src/luxiango_agents/config.py) | 调用次数、上下文、时间与容量预算 |

当前有四个模型角色：分析、规划、整合、回答。九个图节点还包含执行门、工具执行、人机暂停、回复审核和最终发布；角色数量与节点数量不是一一对应的。四个角色共享模型配置，分别绑定提示词、工具和交接结构，并非四个独立服务。

## 2. 先设计 State，再划分节点

`State` 是一次执行及其暂停恢复期间的内部记录，不直接作为前端响应。当前使用 `TypedDict` 描述字段，消息使用 `Annotated[list[BaseMessage], add_messages]` 合并；模型交接、工具参数与用户提交另外通过 Pydantic 校验，不能把 `TypedDict` 当作运行时校验器。

| 状态类别 | 当前字段 | 更新原则 |
| --- | --- | --- |
| 对话与已确认信息 | `messages`、`confirmed_inputs` | 消息通过 reducer 合并；确认信息保留最近 24 项 |
| 请求上下文 | `location`、`tool_policy` | 来源于服务端请求；恢复时可更新策略及定位，不接受模型伪造定位 |
| 控制流 | `next_step`、`active_agent` | 节点写入有限路由值，条件边映射到注册节点 |
| 阶段交接 | `analysis`、`integration` | 保存通过契约校验的结构化结果 |
| 人机交互 | `pending_input`、`unanswered_calls` | 保存待确认卡片及尚未配对的工具调用 |
| 预算与修复 | `tool_calls`、`stage_steps`、`stage_feedback` | 实际执行、角色调用与格式修复分别计数 |
| 查询证据 | `route_requested`、`route_result`、`route_results`、`route_notice`、`map_attempts` | 按路段维护事实、失败说明与重复查询记录 |
| 草稿与审核 | `draft_reply`、`reviewed_reply`、`review_attempts` | 草稿私有，只有审核后的回复进入最终发布 |

设计时注意：

1. 节点返回局部更新，例如 `{"analysis": data, "next_step": "plan"}`，不要直接修改传入状态里的列表和字典。
2. 未声明 reducer 的字段通常按替换语义更新；当前 `stage_steps` 等字典由节点复制后合并旧值，并非自动递归合并。
3. `add_messages` 按消息 ID 合并，可以更新已有消息；它不等同于普通列表拼接。带 reducer 的字段返回空列表，也不能默认理解为清空。
4. 状态只放能被所选 checkpointer 序列化的值，不放 HTTP 客户端、模型对象、连接池、锁或密钥；这些资源由应用生命周期管理。
5. 分清用户输入、真实工具事实、模型摘要和待审草稿。阶段交接以数据消息传递，不提升为系统指令。

Reducer 与消息合并语义参见 [LangGraph 状态文档](https://docs.langchain.com/oss/python/langgraph/graph-api-state)。

## 3. 节点如何划分

节点边界应对应明确职责，也决定哪里可以保存进度、重试或暂停。外部调用、人工确认和对外发布分别划分，便于控制重放与副作用。

| 图节点 | 职责与输出 | 是否调用模型或外部服务 |
| --- | --- | --- |
| `analyze` | 分析目标、子任务、已知条件；通过 `submit_analysis` 交接，或提出确认请求 | 分析角色调用模型 |
| `plan` | 决定查询工具与参数；没有工具调用时转整合 | 规划角色调用模型 |
| `integrate` | 整理事实与限制；通过 `submit_integration` 决定回答或补查 | 整合角色调用模型 |
| `gate` | 检查工具开关与角色权限；验证 HITL 卡片，同批业务调用在确认前不执行 | 不执行业务查询 |
| `human_input` | 调用 `interrupt`；恢复后补齐工具消息、记录用户确认并重置本轮执行预算 | 不在暂停前查询外部服务 |
| `tools` | 校验业务参数、扣预算、执行工具、记录证据和日志 | 顺序调用业务工具 |
| `draft_answer` | 生成私有回复草稿；仍可请求用户确认；路线请求无有效证据时直接准备保守回复 | 回答角色调用模型，直接兜底分支除外 |
| `review_answer` | 核对回复与真实证据；决定通过、重写或保守结束 | 独立审核器；部分不合格证据可提前拒绝 |
| `answer` | 发布审核后的文本和可公开的路线事件 | 不再次调用模型 |

`submit_analysis` 和 `submit_integration` 是结构化交接工具，由编排层消费，不进入业务工具执行。`integrate` 请求 `replan` 时必须给出非空 `reason`。交接或卡片格式错误回到发起角色修复，保留并消耗该角色预算。

## 4. 边与条件路由

固定后继用 `add_edge`；存在分支时用 `add_conditional_edges`，路径只读取状态，不在路径函数中再请求模型或调用工具。当前固定边是 `START → analyze`、`human_input → analyze`、`answer → END`。

以下图展示主要业务路径；完整分支以随后路由表为准。

```mermaid
flowchart TD
    S([START]) --> A[analyze 分析]
    A -->|有效交接| P[plan 规划]
    A -->|请求确认| G{gate}
    P -->|工具调用| G
    P -->|无需工具| I[integrate 整合]
    G -->|业务查询| T[tools 执行]
    G -->|有效卡片| H[human_input 暂停]
    G -->|卡片无效| R[返回发起角色修复]
    R --> A
    R --> P
    R --> I
    R --> D[draft_answer 草稿]
    H -->|Command 恢复| A
    T -->|参数修正或消歧| P
    T -->|继续查询| P
    T -->|路线查询结束| I
    I -->|需要补查| P
    I -->|请求确认| G
    I -->|可回答| D
    D -->|请求确认| G
    D -->|有草稿| V[review_answer 审核]
    D -->|无有效路线证据| O[answer 发布]
    V -->|路线草稿未通过且有余量| D
    V -->|通过或保守回复| O
    O --> E([END])
```

| 起始节点 | `next_step` → 后继节点 |
| --- | --- |
| `analyze` | `analyze` → 自身修复；`gate` → 执行门；`plan` → 规划 |
| `plan` | `gate` → 执行门；`integrate` → 整合 |
| `integrate` | `integrate` → 自身修复；`gate` → 执行门；`plan` → 补查；`draft_answer` → 草稿 |
| `gate` | `tools` / `human_input` → 对应节点；`analyze` / `plan` / `integrate` → 发起角色修复；`answer` → `draft_answer` |
| `tools` | `plan` → 继续规划；`integrate` → 整合 |
| `draft_answer` | `gate` → 确认；`review_answer` → 审核；`answer` → 发布保守回复 |
| `review_answer` | `draft_answer` → 重写；`answer` → 发布 |

特别注意 `gate` 的 `answer` 路由值实际映射到 `draft_answer`，因为回答角色的内部名称是 `answer`，但它生成草稿的图节点名不同。

当前路由写法示意：

```python
builder.add_conditional_edges(
    "plan",
    lambda state: state["next_step"],
    {"gate": "gate", "integrate": "integrate"},
)
```

每条回边都要回答三个问题：为什么回退、保留什么状态、何时停止。不要在同一分支混用无条件出边与条件出边来表达互斥选择；以后引入 `Command(goto=...)` 时也需检查已有出边，避免意外调度多条路径。图编译不能代替业务分支覆盖测试。控制流基础见 [LangGraph Graph API](https://docs.langchain.com/oss/python/langgraph/graph-api)。

## 5. 多轮澄清与暂停恢复

### 5.1 一次澄清的完整过程

1. 任一模型角色发现缺信息、地点歧义或证据冲突，调用 `request_human_input`，给出问题和结构化卡片。字段由本次需求决定，不预置固定城市、起终点表单。
2. `gate` 校验卡片。每批最多一个确认请求；同批业务调用延后执行。卡片无效时返回原角色修正，不产生业务查询副作用。
3. `human_input` 执行 `interrupt(pending)`，将控制权交还调用端。`stream()` 捕获中断，签发随机 `resume_token`，通过 SSE 的 `input_required` 返回公开卡片。
4. 本次 HTTP 流发送 `done` 后结束，释放请求并发槽位；图仍处于等待输入状态。这里的 `done` 表示流结束，不表示整项任务已完成。
5. 用户提交后，服务端先用 `peek` 找到内部线程并读取 checkpoint，按保存的卡片校验 `values`、`custom_values`。字段类型、真实选项、条件显示和必填关系均以服务端记录为准。
6. 校验通过后 `claim` 一次性消费凭据，用原 `thread_id` 传入 `Command(resume=...)`；校验失败不消费凭据，允许修正后重交。
7. 恢复后的节点补齐 `ToolMessage`：确认调用得到用户提交，同批未执行调用得到 `skipped`。写入用户可读摘要和保留类型的值，再从 `analyze` 重新判断需求。
8. 若仍缺信息，可以再次暂停，并签发新凭据。取消直接结束并清理 checkpoint，不再调用模型或业务服务。

恢复调用的核心形式如下，实际项目还通过 `update` 刷新策略与可选定位：

```python
config = {"configurable": {"thread_id": saved_thread_id}}
resume = {"values": validated_values, "custom_values": validated_custom_values}
async for update in graph.astream(Command(resume=resume), config=config):
    ...
```

`interrupt` 恢复会重新进入所在节点，不能假设从暂停语句后一行继续执行。暂停前只读取状态；把写数据库、扣费、通知等操作放在可控制重放的边界，并按业务需要使用幂等键。不要用宽泛的异常捕获吞掉中断控制信号。官方语义见 [Interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts)。

### 5.2 恢复后保留与重置什么

保留原线程消息、工具记录、`route_requested` 和已确认输入；不把客户端历史再次加入原图，以免重复消息或覆盖服务端上下文。用户补充后重置角色步数、业务查询次数、反馈、分析与整合摘要、当前 `route_result`、地图尝试记录和回复审核状态。

当前 `route_results` 列表保留此前已核验的多段路线，支持查询 A→B 后确认第二段条件，再继续 B→C；同一路段更新时替换旧结果。它与恢复时清空的单个 `route_result` 不同。扩展涉及用户修改已查询路段时，应依据城市、地点、偏好及有效时间使受影响证据失效，避免复用过期路线。

例如“振华苑去金湖广场”缺城市时只确认城市；补齐后先查询真实地点，有同名候选再发选择卡片。不要重复要求用户填写已经明确且未变化的起终点，也不能猜测城市或坐标。卡片协议详见 [HUMAN_IN_LOOP.md](HUMAN_IN_LOOP.md)。

## 6. 工具失败、重试与降级

需要区分三类操作：传输失败后重试同一请求、修正参数后重新规划、切换供应商兜底。它们的原因、预算和证据含义不同。

### 6.1 当前实现

| 情况 | 当前处理 |
| --- | --- |
| 交接或卡片格式错误 | 返回发起角色修复，计入角色调用预算 |
| 工具参数校验失败 | 返回 `invalid_arguments`，不扣业务执行次数，由规划修正或请求澄清 |
| 地点歧义 | 保留真实候选，由 Agent 发起确认；不能切换供应商绕过歧义 |
| 交通无覆盖、空结果、无路线或服务不可用 | 在工具组合层按策略尝试腾讯地图；不是图中的独立地图节点 |
| 地点查无匹配 `place_not_found` | 按兜底策略尝试地图；与地点重名区别处理 |
| 地图故障、额度不足或超时 | 返回无法核实的结果，不用模型记忆补全可行路线 |
| 同组地点已尝试地图核验 | 通过 `map_attempts` 阻止重复请求，返回 `already_attempted` |
| 工具次数或角色次数耗尽 | 分别终止为 `TOOL_LIMIT`、`PLANNING_LIMIT` |
| 模型调用失败 | 模型客户端配置 `max_retries=0`，不会自动重试 |
| 一般未处理异常或整轮超时 | 服务层发送错误事件，清理未暂停线程 |

业务工具当前没有配置 LangGraph `RetryPolicy`。部分预期失败被转换为工具结果供规划或整合处理；其他异常向外传播。路线回复审核最多两轮，第一次拒绝可重写一次，第二次仍不通过则发布保守说明并清空可发布路线；普通回复审核失败直接给出保守说明。

### 6.2 扩展建议：有限重试

如果增加自动重试，应只针对明确的暂时性失败，优先包在单个可重放的外部操作上。当前 `tools` 一个节点顺序执行多个调用，直接给整个节点加重试可能重复已经成功的查询。

建议策略：连接失败、部分超时和可恢复 5xx 可有限重试；参数错误、权限错误、明确额度耗尽和业务上的无路线不重试。429 应区分短期限流与配额耗尽，尊重供应商等待提示及剩余总预算。使用指数退避与抖动，限制总尝试次数；图、SDK、HTTP 层只指定一层负责自动重试，避免次数相乘。

以下是未来拆出单次只读查询节点后的示意，不是当前已启用配置：

```python
from langgraph.types import RetryPolicy

# call_readonly_api 为一个可安全重试的查询节点。
# is_transient 为业务自定义异常分类函数，不匹配参数错误或取消。
builder.add_node(
    "call_readonly_api",
    call_readonly_api,
    retry_policy=RetryPolicy(max_attempts=3, retry_on=is_transient),
)
```

重试节点需要抛出匹配异常；如果已经捕获并返回 `{"status": "unavailable"}`，`RetryPolicy` 不会把它视为节点异常。`max_attempts=3` 包含首次执行。每次真实请求都应记录用量和耗时，不能只统计最终成功次数；写操作还需稳定幂等键或补偿方案。参见 [LangGraph 节点重试文档](https://docs.langchain.com/oss/python/langgraph/graph-api-nodes)。

## 7. checkpoint 与持久化

### 7.1 当前生命周期

`builder.compile(checkpointer=InMemorySaver())` 启用进程内 checkpoint。普通新请求创建随机内部 `thread_id`；只有带有效暂停凭据的请求才使用原线程继续执行。会话 ID、请求 ID、消息 ID、图线程 ID 与恢复凭据各有用途，不能互相替代。

| 场景 | checkpoint 与恢复凭据处理 |
| --- | --- |
| 成功完成 | 删除该线程 checkpoint |
| 已成功发出暂停事件 | 保留线程，等待下一次确认 |
| 用户取消 | 消费凭据并删除线程，不执行后续查询 |
| 未暂停时异常、超时或断线 | `finally` 清理线程 |
| 暂停凭据到期 | 后续请求触发惰性清理，同时删除对应线程 |
| Agent 进程重启 | 内存 checkpoint 与凭据映射均丢失，需重新发起 |

默认最多等待 128 个确认，凭据有效期 900 秒。凭据只映射内部线程与到期时间，不向客户端暴露完整图状态。已暂停后即使客户端未成功收到卡片，等待状态仍可能保留到 TTL 清理。

后端 MySQL 保存会话、轮次、文本、交互记录和工具产物；Redis 用于会话锁、登录态及用量等。它们当前没有替代 LangGraph checkpointer。业务会话能重新加载，不代表暂停图可以跨进程恢复。Checkpoint 与跨线程长期记忆 Store 的职责也不同，参见 [LangGraph 持久化说明](https://docs.langchain.com/oss/python/langgraph/persistence)。

### 7.2 扩展建议：跨重启恢复与多实例部署

持久化恢复需要一起设计存储、凭据和执行所有权，不能只替换 `InMemorySaver`：

1. 按数据库与锁定版本选择兼容的持久化 checkpointer，评估序列化、异步支持、迁移及清理能力。SQLite 适合本地验证；多实例服务需共享可靠存储。当前依赖没有接入持久化 saver。
2. 将暂停凭据到线程、用户、会话、卡片版本和到期时间的映射一并持久化，用事务或原子操作完成“校验版本并领取执行权”。仅持久化 checkpoint、仍把凭据留在内存，重启后依旧无法恢复。
3. 同一线程只允许一个运行者；使用有期限的执行租约和 fencing token 或版本检查，防止旧运行者覆盖新结果。持久化数据库本身不等于调度锁。
4. 若要求进程崩溃后重试，需修改当前“失败即删 checkpoint”的策略，定义可恢复失败、保留时长和显式取消状态。
5. checkpoint 提交与 HTTP 返回无法天然组成原子事务。定义重复提交、领取后崩溃、凭据轮换和响应丢失的处理，保存可重放结果或提供幂等重交机制。
6. 为图、状态和提示词配置记录版本。发布时保持未结束线程能识别原节点名、字段和中断顺序，或明确终止旧线程后重新发起。
7. 对消息、位置和候选地址设置访问与保留范围；历史 checkpoint、暂停凭据和外部工具产物应有一致的到期与清理规则。

## 8. 并发：请求、工具与状态合并分别设计

### 8.1 当前并发模型

| 层级 | 当前实现与边界 |
| --- | --- |
| 不同请求 | Agent 使用异步执行与进程内 `asyncio.Semaphore`，默认最多 8 个活跃请求，满载立即返回 `SERVICE_BUSY` |
| 同一业务会话 | 后端使用 Redis 会话锁，并校验恢复凭据所属用户和待确认记录 |
| 同一暂停凭据 | `PendingInputs.claim()` 用进程内 `pop` 一次性消费；只覆盖当前进程，不是分布式锁 |
| 同一图内部 | 角色阶段按依赖顺序执行，`tools` 中通过 `for` 循环逐个 `await`，不并行执行模型的一批工具调用 |
| 单个地图工具内部 | 起点、终点解析使用 `asyncio.gather` 并发，再依据解析结果规划 |
| 等待用户 | 发出暂停事件后结束 HTTP 流，释放活跃请求槽位，由单独的暂停容量控制等待数量 |

共享图定义和客户端连接池可以复用，但状态、定位、工具策略、日志和用量必须按请求隔离。当前执行上下文使用 `ContextVar` 并在 `finally` 恢复，不能改成共享的“当前用户”或“当前定位”字段。

多进程下每个进程各有 8 个槽位，不能当作全局上限。当前 HITL 内存状态也无法跨 worker 访问；保持单 Agent 进程，或先实现共享恢复能力。粘性路由只能缓解请求落错进程，不能解决重启丢状态。

### 8.2 扩展建议：图内 fan-out / fan-in

只有输入齐备、互不依赖且不需要用户确认的只读查询才适合并行。分析、规划、整合和审核存在先后依赖；地点消歧也必须先完成，不能为了并行提前调用路线服务。

固定分支可分别查询后汇聚；数量由规划结果决定时，可用 `Send` 将子任务发给同一工作节点。汇聚后再由单一整合节点写控制字段，见 [Send 与 Command](https://docs.langchain.com/oss/python/langgraph/graph-api-send-command)。

静态双分支汇聚示意，以下节点均为扩展方案：

```python
builder.add_edge("dispatch", "query_a")
builder.add_edge("dispatch", "query_b")
builder.add_edge(["query_a", "query_b"], "merge_results")
```

实现前需明确：

- **状态合并**：并行节点不能同时覆盖 `next_step`、`route_result` 或无 reducer 的列表。用独立输出字段，或按 `task_id` / 路段键设计 reducer；同键冲突需定义版本及取舍规则。当前串行 `State` 不能直接用于多写者。
- **确定性**：不要按完成先后决定路线展示顺序。结果携带原任务序号，汇聚时排序、去重；列表合并也不能自动实现外部请求幂等。
- **共享预算**：实际发起前统一分配工具和供应商额度。不能让分支各读一次旧 `tool_calls` 后自行加一，否则可能超支或覆盖计数。
- **限流与失败**：为供应商单独限制并发；区分可保留部分成功和必须全部成功。一个分支失败时按规则取消或收集其他分支，不把失败当作空成功。
- **人工输入**：并行分支先汇总待确认项，再由协调节点发出卡片。当前协议只返回一个中断卡片，不支持直接暴露多个并行 `interrupt`。
- **取消与副作用**：兄弟任务、连接和并发槽位要全部收尾；不要吞掉取消异常。查询结果、日志和用量记录的收集也需支持并发写入。

固定分支等待与汇聚的基础机制见 [LangGraph 分支与循环](https://docs.langchain.com/oss/python/langgraph/graph-api-control-flow)。

## 9. 超时、预算与防止死循环

当前默认值来自 `Settings`，部署环境可覆盖：

| 配置 | 默认值 | 作用 |
| --- | --- | --- |
| `MAX_PLANNING_STEPS` | 12 | 四个模型角色分别限制调用次数，包括格式修复和回退 |
| `MAX_TOOL_CALLS` | 4 | 本轮实际业务工具执行数，参数校验失败和跳过不扣；已经执行但失败仍计数 |
| `MAX_OUTPUT_TOKENS` | 1024 | 模型输出预算 |
| `REQUEST_TIMEOUT_SECONDS` | 120 秒 | 单次活跃 HTTP 执行总预算，不包含暂停后用户思考时间 |
| `PROVIDER_TIMEOUT_SECONDS` | 20 秒 | 模型与交通 HTTP 客户端超时配置 |
| `TENCENT_MAP_TIMEOUT_SECONDS` | 8 秒 | 地图单次 HTTP 请求超时配置 |
| `TENCENT_MAP_BUDGET_SECONDS` | 20 秒 | 一次地图规划分支的总时间预算 |
| `MAX_HISTORY_MESSAGES` | 40 | 传入已完成历史的消息数量上限 |
| `MAX_MESSAGE_CHARS` / `MAX_CONTEXT_CHARS` | 8000 / 16000 | 单条消息与累计上下文字符上限 |

此外，图设置 `recursion_limit = max_planning_steps * 10 + 16` 作为图执行步数兜底，不等于业务工具次数。`integrate → plan` 不刷新预算；只有有效用户补充开始新一轮时刷新角色、查询与审核预算。连续澄清还受上下文、TTL 和暂停容量限制，不应静默截断历史来绕过限制。

扩展自动重试时，将退避、重试次数、工具内部子请求和剩余整轮 deadline 一起计算。一个业务工具可能对应多个真实 HTTP 请求，业务工具次数不能替代供应商调用量统计。

## 10. 流式输出、可观测性与资源释放

图内部订阅 `messages`、`updates`、`custom` 三类流。服务对外仅发布允许的事件：`answer_delta`、`route`、`input_required`、`tool_log`、`done` 或 `error`；不能把整个 checkpoint、规划草稿或模型内部工具调用直接透传。

模型草稿与审核在后台完成，最终 `answer` 节点发布文本，展示层再分段发送。因此界面看到的流式片段并不意味着未经审核的模型 token 已直接输出。HITL 的问题则由公开卡片流程发送。

HTTP 层用 `asyncio.timeout` 限制总执行时间，`while_connected` 独立监听断线，`aclosing` 确保生成器退出时运行清理逻辑。请求完成、超时、取消和断线都要释放并发槽位，清理或按暂停策略保留 checkpoint；当前槽位归还做了重复调用保护。

排障建议关联用户、业务会话、轮次、请求、内部线程、节点、工具及尝试次数，记录路由原因、耗时、错误分类、预算和审核结果。完整恢复凭据、密钥与敏感定位不应进入普通日志。当前已有工具日志、模型用量和审核记录；完整的逐节点 tracing 属于可继续补充的能力。

## 11. 修改状态图时如何验证

优先使用可脚本控制的模型和工具替身，测试节点顺序、状态变化及外部调用次数，再按需要联调真实服务。文档中的扩展方案不能被当成已通过验收的能力。

| 验证目标 | 现有测试入口 |
| --- | --- |
| 角色顺序、工具权限、交接修复、整合回退与循环预算 | [test_stages.py](../agents/tests/test_stages.py) |
| 连续澄清、凭据轮换、取消、过期与恢复后的预算 | [test_human.py](../agents/tests/test_human.py) |
| 卡片校验、控件与提交契约 | [test_cards.py](../agents/tests/test_cards.py) |
| 地点澄清与已确认信息 | [test_clarification.py](../agents/tests/test_clarification.py) |
| 多段路线保留、同段更新、整体审核与事件发布 | [test_multileg.py](../agents/tests/test_multileg.py) |
| 地图兜底、失败去重、保守回答与审核重写 | [test_map_fallback_review.py](../agents/tests/test_map_fallback_review.py) |
| HTTP 入口、错误与超时终态、槽位释放、流式分段及请求状态隔离 | [test_chat.py](../agents/tests/test_chat.py)、[test_streaming.py](../agents/tests/test_streaming.py) |
| 工具策略、日志与真实调用统计 | [test_tool_policy.py](../agents/tests/test_tool_policy.py)、[test_tool_log.py](../agents/tests/test_tool_log.py)、[test_call_metrics.py](../agents/tests/test_call_metrics.py) |

并发满载与等待模型、工具期间的真实 HTTP 断线，应补充针对性集成验证。增加持久化或并行能力时，还需补测：跨进程恢复、同凭据并发提交、领取后进程崩溃、检查点写入失败、乱序结果合并、分支取消、总预算竞争、旧状态版本恢复及重复执行幂等。这些属于扩展验收要求，不代表当前已有实现。

关联阅读：[四角色工作流](AGENT_WORKFLOW.md)、[人机交互协议](HUMAN_IN_LOOP.md)、[腾讯地图接入](TENCENT_MAP.md)、[总体架构](LUXIANGO_ARCHITECTURE.md)。
