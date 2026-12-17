# 分析、规划、整合与回答

Agent 服务由 LangGraph 编排四个实际调用模型的角色，共享当前线程的用户上下文和工具记录。四个角色复用同一模型配置，各自隔离提示词、工具权限与交接契约。外部聊天接口、SSE、路线卡片和分步确认协议保持不变；不提供联网搜索，也不需要博查配置。

| Agent / 图节点 | 职责 | 输出与工具 |
| --- | --- | --- |
| 分析 / `analyze` | 识别目标、子问题、已确认条件和信息缺口 | `submit_analysis` 或 `request_human_input` |
| 规划 / `plan` | 根据分析和执行记录安排查询 | 城市、线路、站点、交通与地图路线工具，以及 `request_human_input` |
| 整合 / `integrate` | 核对交通与地图事实、能力限制和未完成子任务 | `submit_integration` 或 `request_human_input`；可退回规划 |
| 回答 / `draft_answer` | 把整合依据转换成待检查的回复草稿 | 文本草稿或 `request_human_input`；不能调用业务查询 |

`review_answer` 是独立回复检查节点；`answer` 负责发布通过检查的文本与有效路线事件，不再次调用模型。路线请求没有有效结果时，直接发布保守说明。草稿、检查结果及前三阶段内部内容不会流出。

```mermaid
flowchart TD
    START[用户请求] --> ANALYZE[分析 Agent]
    ANALYZE -->|结构化需求| PLAN[规划 Agent]
    PLAN -->|业务查询| GATE{gate：权限与参数校验}
    GATE --> TOOLS[交通查询工具]
    TOOLS -->|缺覆盖/地点/路线或交通故障| MAP[腾讯地图 API 兜底]
    TOOLS -->|参数无效或地点歧义| PLAN
    MAP -->|地点歧义| PLAN
    TOOLS -->|结果| INTEGRATE[整合 Agent]
    MAP -->|结果或无法核实| INTEGRATE
    PLAN -->|无需查询| INTEGRATE
    INTEGRATE -->|缺少可查询信息| PLAN
    INTEGRATE -->|已核对依据| DRAFT[回答 Agent：生成草稿]
    DRAFT --> REVIEW[独立回复检查]
    REVIEW -->|路线未通过且可重试| DRAFT
    REVIEW -->|通过或保守回复| ANSWER[answer：发布回复与路线事件]
    DRAFT -->|无有效路线，直接保守说明| ANSWER
    ANALYZE & PLAN & INTEGRATE & DRAFT -->|需要用户确认| HUMAN[gate 校验卡片并暂停]
    HUMAN -->|用户提交后恢复| ANALYZE
    ANSWER --> END[END]
```

## 查询与地图兜底

规划 Agent 调用 `plan_transit_route`，组合层 `TransitPlanner` 优先使用车来了。结果为 `no_coverage`、`empty`、`no_routes`、`unavailable`，地点缺失 `place_not_found`，或发生 `TRANSIT_UNAVAILABLE` 时，按配置自动调用腾讯地图地点搜索和公交换乘 API。有效交通结果、同一地点和重名地点不会自动切换地图。

地图启用后规划 Agent 也可使用 `plan_map_route` 核验当前同城路线。同一组已核验地点在本轮内不会重复请求地图；地点重名必须基于真实候选确认，不能切换供应商绕过歧义。地图空结果、故障、超时或额度不足不会被模型补成可行方案。地图调用仍受单次 HTTP、分支总预算与整轮超时限制。配置详见 [腾讯地图接入](TENCENT_MAP.md)。

## 提示词与结构化交接

提示词位于 `agents/src/luxiango_agents/prompts/`：`common.py` 维护共享规则，`analysis.py`、`planning.py`、`integration.py`、`answer.py` 分别定义角色职责，`__init__.py` 只注册四个角色。`stage_agents.py` 绑定角色工具并定义交接契约。

分析通过 `submit_analysis` 提交：

```json
{
  "goal": "规划上海人民广场到虹桥火车站的当前路线",
  "tasks": ["查询同城公交地铁路线"],
  "confirmed_context": ["城市：上海", "起点：人民广场", "终点：虹桥火车站"],
  "query_kind": "transit"
}
```

整合通过 `submit_integration` 提交：

```json
{
  "facts": [{"kind": "traffic", "text": "此处为工具实际返回的交通或地图事实"}],
  "answer_outline": ["说明已核验的路线及估算限制"],
  "limitations": ["不保证实时到站"],
  "next_action": "answer",
  "reason": ""
}
```

`query_kind` 允许 `chat/transit/unsupported/mixed`；事实类型允许 `traffic/user/general`，不接收网页事实或来源编号。跨城、未来班次、时刻票价、实时到站和攻略等不可核实请求交接为能力限制，不反复补查。结构由 Pydantic 严格校验；交接格式错误由原角色修正。

缺少仍可查询的子任务时，整合设置 `next_action=replan` 并附非空 `reason`，交回规划且保留已用预算。用户历史、工具记录、已核验路线和交接信息以数据消息传入，不提升为系统指令；角色调用只注入公共规则和当前角色职责。

## 人机确认、检查与预算

四个角色都可通过 `request_human_input` 请求补充、消歧或确认。城市必须由用户明确提供，缺失时用 `text` 填写；其他真实候选优先使用选择控件。卡片错误由发起角色修正；有效提交后从分析恢复，清除旧分析、整合、路线核验与重试状态，保留线程对话和工具记录。取消、完成、异常及断线会清理对应检查点。

只有实际查询且结构有效的路线能支持乘车方案。回答草稿由独立检查 Agent 核对用户条件和已核验路线；路线草稿未通过时最多再生成一次，仍未通过则不发布路线卡片，改为说明无法核实。没有路线结果的普通回复同样经过检查，防止以模型记忆提供可执行路线。

`MAX_PLANNING_STEPS=12` 分别限制四个角色在一次请求内的调用次数。`MAX_TOOL_CALLS=4` 只统计实际业务查询；交接和 HITL 不扣此额度，但确认工具仍计入执行用量。用户有效补充后重置本轮预算。正常完成通常包括四个角色调用及一次独立检查；用量回调汇总实际模型、工具和腾讯地图 API 调用，不按固定次数估算，整轮仍受 120 秒超时限制。

离线测试覆盖角色顺序与权限、交接修复、整合退回规划、各角色的 HITL 与恢复、地图兜底与消歧、审查重写、预算和用量统计。真实模型及腾讯地图服务需使用开发者有效配置验收。修改后在原终端重启 Agent。
