# 腾讯地图规划与微信、H5 接入

地图查询在 Python Agent 服务端执行。小程序和 H5 使用同一个聊天接口，不直接请求地图 WebService，不持有其密钥。正文和确认卡片不介绍内部服务商；地图产品自身的页面保留真实名称。

## 路由规则

```mermaid
flowchart TD
    CHAT[城市、起终点与确认偏好] --> CLL[车来了规划]
    CLL -->|有效方案| CHECK[完整性与可行性校验]
    CLL -->|无覆盖/地点缺失/无路线/异常| POI[腾讯地图地点解析]
    POI -->|重名或缺少地点| HITL[用户确认]
    HITL --> CHAT
    POI -->|唯一且有效坐标| MAP[腾讯公交换乘规划]
    MAP --> CHECK
    CHECK -->|有效| REVIEW[私有草稿与独立回复检查子 Agent]
    REVIEW -->|通过| ANSWER[正文与路线卡片]
    REVIEW -->|两次拒绝| STOP[明确无法推荐]
    MAP -->|空结果/额度不足/失败| STOP
```

`TransitPlanner` 在主交通无覆盖、缺少地点、无路线或异常时自动使用已启用的腾讯地图，不依赖模型再次选择工具。`plan_map_route` 提供直接地图规划。相同参数本轮只核验一次，不反复消耗额度。同名地点先确认，不凭搜索排名替用户选择。

最终模型回复先作为私有草稿，独立检查子 Agent 核对真实方案与用户要求后才发送。没有有效方案时不推荐；未到首班/已过末班的 301/302 方案被剔除。审核拒绝最多重写一次，再次拒绝明确无法确认符合条件。全部模型 Token 计入原请求；接口估算与审核不保证实时到站。

跨城、未来时刻、票价、时刻表和攻略超出已接入能力时明确说明无法核实，不借当前同城规划冒充结果。联网搜索及相关配置、来源卡片已移除；用量中间件现在统计模型 Token、模型调用次数、工具执行次数和腾讯地图 API 请求次数。

## 配置

在 `agents/.env` 中增加以下配置，已有模型和内部凭据继续使用：

```dotenv
TENCENT_MAP_ENABLED=true
TENCENT_MAP_KEY=填写服务端WebServiceKey
TENCENT_MAP_TIMEOUT_SECONDS=8
TENCENT_MAP_BUDGET_SECONDS=20
```

模板默认关闭地图。启用但缺少密钥时 `/health/ready` 返回 503 和 `tencent_map:{enabled:true,configured:false}`；检查不会调用地图或消耗额度。`/health/ready` 同时返回 `tencent_map.status`、按 `place_search`/`transit` 分端点的最近调用状态、`checked_at` 以及是否启用/已配置；这些状态只来自最近 15 分钟内的真实请求结果，过期后回到 `not_checked`。管理后台“服务状态”读取该快照，不会为了显示状态发起新的地图请求。密钥只放在 Agent 服务端，不配置到 H5、微信、Java 后端或聊天内容。

密钥需具备腾讯位置服务 WebService 的地点搜索与公交路线权限，并在控制台配置适合服务器部署的访问限制。当前按 Key 鉴权，不实现 SK 签名；如果该 Key 强制要求 SK 验证，应先按部署要求补充签名适配，不能当作已支持。额度及商业授权以自己的账号设置和服务条款为准。

默认每个 HTTP 请求八秒，整段地图兜底二十秒，仍受聊天整轮超时限制。解析两个端点可并行，唯一地点确认后只发起一次换乘规划，不对超时或错误自动重试。断开聊天连接时取消等待；HTTP 日志中的 `key`、`sig` 查询参数会脱敏，不把原始响应或鉴权错误交给用户。用量中间件按请求统计模型 Token、模型调用次数、各工具执行次数以及腾讯地图 `place_search`/`transit` 实际请求次数（含失败与取消），随 Redis 快照回传后端，不进入 SSE。

部署模板的地图配置已同步，PM2 会转交这四个环境变量。修改后在开发者自己的终端重启 Agent，前后端需要使用支持新事件的版本。

## 服务契约与归一化

- 地点搜索：`GET /ws/place/v1/search`，使用 `boundary=region(城市,0)`，限制城市内搜索。仅保留返回的有效地点与 GCJ-02 坐标；候选名称、地址和城市仍需匹配。
- 公交换乘：`GET /ws/direction/v1/transit/`，`from/to` 均为 `纬度,经度`。推荐、少换乘、少步行和较快分别映射到对应 `policy`。
- 腾讯返回的 `duration` 单位为分钟，统一转为内部秒；距离保持米。公交、地铁分别转为 `bus/metro`，按乘车段计算换乘次数。
- `station_count` 保留为经停站数，不伪装成原接口的 `via_stops`；不输出没有依据的价格或实时到站。明确停运、铁路或未知段类型不会变成有效公交路线。
- 地图最多返回前三个完整可用方案，页面卡片展示第一条。仅使用实际地图返回字段。

参数与单位依据[腾讯路线规划文档](https://lbs.qq.com/service/webService/webServiceGuide/webServiceRoute)，地点查询依据[地点搜索文档](https://lbs.qq.com/service/webService/webServiceGuide/webServiceSearch)。

## SSE 与两端展示

新增非终止业务事件 `route`，只从实际查询成功的路线构造：

```text
event: route
data: {"origin":{"name":"人民广场","address":"上海","latitude":31.228825,"longitude":121.474948},"destination":{"name":"虹桥火车站","address":"上海","latitude":31.193918,"longitude":121.320123},"preference":"recommended","duration_seconds":1800,"walking_distance_meters":120,"transfers":0,"lines":["地铁2号线"]}
```

示例只说明字段，不代表当前真实查询。Java 和前端均重建白名单字段，拒绝无效坐标、非有限数、过大的摘要和未知偏好。事件不包含供应商名称、密钥、原始结果或可任意指定的外链，链接由前端固定 HTTPS 模板生成。`route` 不结束接收；路线保存在本轮消息下方，不进入发给模型的文本历史。中断保留已收到的卡片，重试前清空。

多段行程（例如 A→B→C）按行程顺序分别查询 A→B、B→C。Agent 在 `route_results` 中保留各段核验结果，独立审核完整行程后，每段发送一个 `route` 事件；同一段的重新查询替换该段结果。HITL 确认和补查后继续保留此前的路段，未通过审核的行程不发布卡片。每段卡片展示自己的起终点、线路、耗时和地图链接，并标记“第 1 段、第 2 段……”。每段内仍展示第一条可用方案。

后端会话历史使用 `artifacts.routes` 数组保存所有路段，`artifacts.route` 保留最近一段以兼容旧客户端。前端优先恢复数组，同时兼容只有单条 `route` 的历史数据；旧历史中已经被覆盖的路段无法自动补回，需要重新查询。

| 平台 | 地图交互 |
| --- | --- |
| H5，包括微信内的 H5 页面 | 用户点击后打开腾讯地图 Web 路线页面，传入真实起终点及偏好；浏览器限制弹窗时可复制路线链接 |
| 微信小程序 | 使用 `uni.openLocation` 查看目的地；卡片保留路线摘要，也可复制完整路线链接到浏览器查看 |

微信原生查看位置使用 GCJ-02，见 [uni.openLocation](https://uniapp.dcloud.net.cn/api/location/open-location)。H5 链接依据[腾讯地图 URI 路线接口](https://lbs.qq.com/webApi/uriV1/uriGuide/uriWebRoute)。两端都可复制链接，不依赖任意外链的 `web-view` 权限。

本次未嵌入 H5 JS 地图 SDK，也未注册微信路线规划插件；小程序“查看目的地”不是在小程序内打开整条公交路线。外部地图会重新计算路线，不能保证与先前摘要完全一致，也不自动获取用户当前位置。若后续需要页内路线绘制或插件导航，应单独接入对应前端 Key、域名和插件权限。

## 验证范围

离线夹具覆盖无站点、无覆盖、无路线和交通异常的地图兜底，唯一地点、重名确认及恢复，分钟转秒，停运或非法坐标，地图超时与鉴权错误，密钥脱敏，以及中英文 SSE 分块和路线链接编码。后端转发使用纯内存测试，H5 与微信分别构建，不启动监听服务。

真实腾讯接口授权、实际站点覆盖和微信真机地图打开行为需要使用开发者的有效 Key 与设备验证；离线测试不代表已完成真实联调。

## 错误排查与数据清理

终端日志输出 `tencent_request operation=/ws/place/v1/search status=...` 和 `/ws/direction/v1/transit/` 的操作路径与状态码，不输出 Key、完整 URL 或原始响应。微信/H5 不持有 WebService Key。状态码 `121` 表示当前 Key 的每日调用量达到上限；需在腾讯位置服务控制台核对额度、等待恢复或调整有效服务端 Key。地点解析失败时无法构造真实坐标，因此不能跳过地点核验硬调公交接口。

后端启动应用 `V4__remove_web_search.sql`：删除搜索次数字段，清理历史来源与搜索阶段，保留会话正文、路线和确认记录。启动清理器只移除当前 Redis 命名空间中旧用量快照的搜索计数字段，保留 Token、原 TTL 和登录态。不重建数据库，不清空 Redis。`V5__execution_call_usage.sql` 为 `chat_request` 增加 `model_calls`、`tool_calls`、`tool_counts`、`tencent_api_calls`、`tencent_api_counts`，历史请求保持 NULL 并显示为未报告，不回填估算值。部署时同时更新 Agent、Java 和两端前端，分别在自己的终端重启服务。
