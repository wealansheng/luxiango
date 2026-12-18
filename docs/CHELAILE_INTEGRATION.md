# 车来了内置接入

车来了能力运行在 `agents` 的 Python 包内，已取消独立 Node HTTP/MCP 服务及其部署入口。

## 来源与许可

移植来源为 [Justintunsday/chelaile-api-server](https://github.com/Justintunsday/chelaile-api-server) v2.0.0 运行包，源提交 `422402a5c6434e858f3525ad7001cae8a034a04b`。保留的城市数据、MIT 许可和来源清单位于 `agents/src/luxiango_agents/data/`。协议签名、AES 解密、响应信封及搜索/路线/站点/来车字段转换在 `providers/upstream.py`。

## 开放能力

| Agent 工具 | 功能 |
| --- | --- |
| list_cities | 城市与真实城市 ID |
| search_transit | 线路、站点及地点搜索 |
| plan_transit_route | 同城公交地铁规划，保留腾讯路线兜底 |
| nearby_stops | 本人位置或指定地点附近站点 |
| line_detail | 线路方向、站点、首末班、票价及车辆 |
| nearest_bus | 指定方向与候车站的最近来车预测 |

逆地理编码仅供定位城市核验，不作为第七项用户工具。最近来车不要求手机位置，使用线路详情中的真实 `order` 与 `sn`，不以数组下标计算站序。无车辆不表示停运，无 ETA 不虚构到站时间。

## 定位和坐标

聊天发送区提供“定位查附近”与“输入城市和地点”。授权拒绝、超时或平台不可用时直接手填；明确输入地点时优先该地点。定位使用 WGS-84，经前端、后端和 Agent 校验，只随本轮请求或短期 HITL 检查点使用，不写文本历史。手动地点候选保留坐标类型，GCJ-02 转换后再请求附近接口。

微信定位需在平台完成相应权限与隐私声明并真机验证。H5 使用 HTTPS（localhost 可本地调试）。不使用服务端 IP 冒充手机位置，不持续定位。定位配置和实机限制见 [uni-app 官方文档](https://uniapp.dcloud.net.cn/api/location/location.html)。

## 运行与升级

运行 `uv sync --project agents --locked`，启动 Agent 即可。旧 `CHELAILE_BASE_URL`、`CHELAILE_API_KEY` 和交通进程的 `API_KEY` 不再需要。已有 PM2 部署应先停止并删除旧 `luxiango-chelaile` 项，再按新 `deploy/ecosystem.config.cjs` 更新进程；这一步由实际部署执行，仓库变更不自动操作线上进程。

交通健康信息位于 Agent `/health/ready` 的 `chelaile` 字段，反映城市资源和最近十五分钟实际调用。未调用与调用成功可区分；读取健康状态不请求交通上游。

## 验证

`agents/tests/test_upstream.py` 对照 Node 固定向量验证签名和解密，并模拟真实上游验证六项能力的必要转换、方向确认、真实站序、定位与手填、无 ETA 和异常。运行 `scripts/check.ps1` 验证各层；可选 `agents/.venv/Scripts/python.exe scripts/transit_smoke.py` 检查真实上游。微信手机定位须另行真机验收。
