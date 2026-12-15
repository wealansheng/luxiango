# 分析、规划、整合与回答

Agent 服务内有四个实际调用模型的角色，由 LangGraph 顺序编排，共享当前线程的用户上下文和工具记录。当前复用同一套模型与凭据，各角色的提示词、可调用工具和交接契约独立；无需启动四个服务。外部聊天接口、SSE 和分步卡片协议不变。

| Agent / 图节点 | 职责 | 输出与工具 |
| --- | --- | --- |
| 分析 / `analyze` | 识别目标、子问题、已确认条件和信息缺口 | `submit_analysis` 或 `request_human_input` |
| 规划 / `plan` | 根据分析和执行记录安排业务查询 | 车来了工具、`search_travel`、`request_human_input`；无需查询时结束规划 |
| 整合 / `integrate` | 核对交通事实、网页证据、来源和未完成子任务 | `submit_integration` 或 `request_human_input`；可退回规划 |
| 回答 / `answer` | 将整合依据转换为用户可读回复 | 流式文本或 `request_human_input`，不能调用业务工具 |

```mermaid
flowchart TD
    START[用户消息] --> ANALYZE[分析 Agent]
    ANALYZE -->|结构化需求| PLAN[规划 Agent]
    PLAN -->|需要查询| TOOLS[车来了 / 博查执行节点]
    TOOLS -->|补充或修正查询| PLAN
    TOOLS -->|结果与证据| INTEGRATE[整合 Agent]
    PLAN -->|无需查询| INTEGRATE
    INTEGRATE -->|缺可查询的子任务| PLAN
    INTEGRATE -->|已核对依据| ANSWER[回答 Agent]
    ANSWER -->|正文增量| SSE[SSE]
    ANALYZE -->|需要用户确认| HITL[校验卡片并暂停]
    PLAN -->|需要用户确认| HITL
    INTEGRATE -->|需要用户确认| HITL
    ANSWER -->|需要用户确认| HITL
    HITL -->|用户提交| ANALYZE
```

## 提示词维护

提示词位于 `agents/src/luxiango_agents/prompts/`：

- `common.py`：四个角色共同遵守的安全、真实性和 HITL 规则。
- `analysis.py`：需求理解与信息充分性，不包含工具执行或答案排版规则。
- `planning.py`：工具选择、交通能力和搜索边界，不负责证据汇总与答案排版。
- `integration.py`：证据核对、冲突处理、来源关联和补查判断。
- `answer.py`：最终表述、引用方式、路线单位和展示规则。
- `__init__.py`：仅注册四个角色的提示词，不再堆放业务规则。

`stage_agents.py` 创建角色实例并绑定各自工具。每次调用只注入公共规则和当前角色提示词，不把其他角色的职责累积成系统提示。用户历史、业务记录、网页摘要和交接信息作为数据传入，不提升为系统指令；前三阶段的内部内容不作为正文输出。

## 结构化交接

分析通过 `submit_analysis` 提交：

```json
{
  "goal": "规划上海人民广场到虹桥火车站的路线并查询周边信息",
  "tasks": ["当前出发的同城路线", "虹桥火车站周边信息"],
  "confirmed_context": ["城市：上海", "起点：人民广场", "终点：虹桥火车站"],
  "query_kind": "mixed"
}
```

整合通过 `submit_integration` 提交：

```json
{
  "facts": [
    {"kind": "traffic", "text": "此处为工具实际返回的交通事实", "source_ids": []},
    {"kind": "web", "text": "此处为已有网页摘要支持的参考信息", "source_ids": ["1"]}
  ],
  "answer_outline": ["先说明交通方案，再给出联网参考"],
  "limitations": [],
  "next_action": "answer",
  "reason": ""
}
```

`query_kind` 允许 `chat/transit/web/mixed`；事实类型允许 `traffic/web/user/general`。这些示例只说明契约，不是内置事实。结构由 Pydantic 校验，禁止额外字段和错误类型；网页事实必须带已有证据编号。结构合法不能替代语义核实，整合 Agent 仍需对照原始工具结果，回答 Agent 可查看原始记录。

缺少可查询的子任务时，整合设置 `next_action=replan`，必须附非空 `reason`；已核对事实和原因交回规划，原有工具与搜索预算继续累计。交接格式错误留在原角色修正，不退回固定表单，不把非法结果交给后续角色。

## HITL、预算与运行

四个角色都遵循“拿不准就询问”的规则，调用同一 `request_human_input`。卡片格式错误由发起角色修正；有效提交后从分析重新检查已确认条件，清除旧分析和整合摘要，保留原线程对话、工具记录及已有证据，不固定重跑全部查询。取消不再调用模型或业务工具。

`MAX_PLANNING_STEPS` 保留原配置名，现在分别限制四个角色在一次请求内的调用次数，默认每角色十二次。`MAX_TOOL_CALLS` 仍只统计实际业务工具；交接和 HITL 不消耗查询额度。用户有效补充后重置各角色与本轮查询预算，整轮 120 秒超时仍覆盖全部阶段。

正常完成通常至少四次模型调用，工具迭代、补查或格式修正会增加次数；相比原来的规划/回答两阶段，延迟和 token 消耗会增加。用量中间件汇总所有阶段实际报告的 token，不按四次固定估算。搜索服务未配置且没有任何可用事实时直接说明配置状态；服务故障继续按原错误流程处理，不让用户提供密钥。

离线回归覆盖四阶段顺序与权限、结构修复、来源编号、整合退回规划、任一角色的 HITL 与恢复、预算、流式隔离和四阶段 token 汇总。真实模型表现及检索质量仍需使用开发者自己的配置验证。修改后在原终端重启 Agent；不需要新增后端或前端服务。
