# 车来了服务接入记录

更新日期：2026-12-16。

## 来源与运行包

- 服务版本：`chelaile-api-server` v2.0.0，MIT 许可证。
- 源码仓库：[Justintunsday/chelaile-api-server](https://github.com/Justintunsday/chelaile-api-server)，源提交 `422402a5c6434e858f3525ad7001cae8a034a04b`。
- 从本地同级源码检出复制 `dist/`、`data/`、依赖清单和许可证；此次没有重新构建原始 TypeScript，也没有手工修改编译代码。
- [BUILD_INFO.json](../chelaile-api-server/BUILD_INFO.json) 记录导入来源和编译产物、数据文件的 SHA-256。运行包依赖锁在导入后做过兼容更新；原有源码构建、Worker 和发布脚本不适用于本运行包。
- 完整接口说明随运行包保留在 [API.md](../chelaile-api-server/docs/API.md)。本项目当前仅验证和接入下面列出的能力。

安装运行依赖后，在 `chelaile-api-server/` 执行 `node dist/api/server.js`。进程默认端口为 8787；项目提供的本地启动脚本加载 `.env`，将监听地址设置为 `127.0.0.1`。Agent 使用 `CHELAILE_BASE_URL` 配置该地址。

## 已接入接口

| 方法及路径 | 参数 | 用途及结果 |
| --- | --- | --- |
| `GET /v1/health` | 无 | 返回服务名称、版本和存活状态 |
| `GET /v1/cities` | `hot_only=false` | 读取城市数据，返回 `cities[].cityId`、`cityName`、数据来源等 |
| `GET /v1/search` | `city_id`、`keyword` | 返回 `lines`、`stations` 和 `pois` 数组 |
| `GET /v1/transit/plan` | `city_id`、起终点名称和 GCJ-02 经纬度、`strategy` | 返回当前出发的公交及地铁候选方案和分段 |

`list_cities` 工具可按中文城市名或拼音筛选结果；`search_transit` 先核验城市 ID 属于真实城市列表，再进行搜索。ID 均保留字符串格式，例如上海为 `034`。

搜索结果进入模型前，只保留相关展示字段，每类最多八项，并限制单个文本字段长度。站点和 POI 的坐标同时保留 `gpsType`；不将搜索结果当作实时到站或已经查询的路线。

`plan_transit_route` 接收城市中文名、起终点名称、偏好，以及可选的用户已确认候选地址。工具内部核验城市、并行搜索起终点，再使用带明确 GCJ-02 标记的真实搜索坐标调用规划接口；不接受模型自报坐标，也不把 WGS-84 坐标当作 GCJ-02。找不到合适坐标或存在多个同名地点时返回澄清信息，等待用户补充地址或确认候选。

偏好 `recommended`、`fewer_transfers`、`less_walking` 分别使用上游策略 0、1、2；`fastest` 使用策略 0 后按已返回候选的耗时排序，避免策略 3 可能漏掉地铁的情况，不保证全局最快。最多返回三条完整方案，耗时以秒、距离以米保留；地铁按 `lineType=1` 归一化，换乘次数按乘车路段计算，不直接采用含义不明确的 `transitCount`。无路线和起终点相同是正常业务结果。

<<<<<<< HEAD
规划结果完整时先交整合 Agent 核对，再由回答 Agent 输出；地点歧义或工具参数问题返回规划 Agent。四个角色均可依据上下文请求结构化确认，不能自行选择重名地点，不由后端固定追问起终点。调用 `request_human_input` 后图暂停，同批业务调用不执行，恢复时补齐未执行说明以保持工具消息协议完整，并从分析 Agent 重新检查已确认信息。职责与交接见 [四 Agent 工作流](AGENT_WORKFLOW.md)。
=======
组合规划层 `TransitPlanner` 在本站点/地点缺失、无覆盖、无路线或交通异常时尝试已启用的腾讯地图，仍不可用时返回无法核实的结果。腾讯地图按自己返回的真实地点规划；原接口地点重名先确认，不擅自切换数据源绕开歧义。有效结果通过统一 `route` 事件展示地图卡片，正文不提内部供应商。详见 [腾讯地图接入](TENCENT_MAP.md)。

规划结果完整时进入最终回复；地点歧义或工具参数问题返回 Agent。Agent 依据上下文自行决定修正参数、输出结构化确认卡片或结束，不由后端固定追问起终点。调用 `request_human_input` 后图暂停，同批业务调用不执行，恢复时补齐未执行说明以保持工具消息协议完整。
>>>>>>> dev

Agent 可根据真实候选生成单选或条件输入卡片。用户提交的选项值连同已保存的标签和说明交还 Agent，由其选用真实名称和地址调用工具；坐标仍由交通 Provider 核验。字段名不决定如何映射路线参数，前后端不内置候选表单模板。卡片保留返回、提交、取消，详见 [自主人机交互](HUMAN_IN_LOOP.md)。

本地调用示例：

```powershell
Invoke-RestMethod 'http://127.0.0.1:8787/v1/health'
Invoke-RestMethod 'http://127.0.0.1:8787/v1/cities?hot_only=false'
Invoke-RestMethod 'http://127.0.0.1:8787/v1/search?city_id=034&keyword=71'
```

城市响应示意，仅展示相关字段：

```json
{
  "origin": "file",
  "cities": [{ "cityId": "034", "cityName": "上海" }]
}
```

搜索返回字段示意，具体内容随上游变化：

```json
{
  "lines": [{ "name": "71路", "lineId": "上游真实字符串ID", "startSn": "起点站", "endSn": "终点站" }],
  "stations": [],
  "pois": []
}
```

## 鉴权、错误与验证

交通服务默认不要求凭据；设置其 `API_KEY` 后，Agent 的 `CHELAILE_API_KEY` 必须匹配，Provider 通过 `X-API-Key` 发送。直接测试健康接口等 `/v1` 路径时也需要该请求头。

Provider 设置网络超时和响应大小上限，检查 HTTP 状态、JSON 及必要字段。上游故障、格式不符或不可用时返回 `TRANSIT_UNAVAILABLE`；不向聊天页面输出原始异常或密钥。

城市明确但不在覆盖列表时返回 `no_coverage`，不再反复要求换城市。启用腾讯地图后，无覆盖、空结果、无路线、无法核验地点坐标和交通上游故障转入腾讯地图规划；同名地点仍先通过分步卡片确认，`same_place` 不搜索。地图结果按实际返回的坐标与线路使用，不转换成实时到站数据，详细流程见 [腾讯地图接入](TENCENT_MAP.md)。

离线运行包测试核验全部导入文件的 SHA-256，检查健康接口、鉴权、参数校验，以及本地城市数据中上海的 ID。Agent 测试覆盖路线偏好、坐标校验、地点消歧、用户地址选择、无路线、同点及上游异常。`scripts/e2e.py` 使用实际运行包完成城市工具调用；`--live-transit` 额外验证上海 71 路搜索及人民广场至虹桥火车站的真实路线。方案数量和耗时随上游变化，不作为固定断言。
