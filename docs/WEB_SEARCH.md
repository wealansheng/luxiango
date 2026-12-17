# 联网搜索已移除

Agent 不提供 `web_search` 或 `search_travel`，不需要博查配置或搜索服务。当前出发的同城公交、地铁路线优先查询交通接口；缺少覆盖、地点、路线或交通异常时，按配置使用腾讯地图 API 兜底。

四 Agent 编排见 [Agent 工作流](AGENT_WORKFLOW.md)，兜底条件、接口和配置见 [腾讯地图接入](TENCENT_MAP.md)。
