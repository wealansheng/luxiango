import asyncio
from typing import Literal

from langchain_core.tools import tool
from pydantic import BaseModel, ConfigDict, Field

from ..providers.chelaile import ChelaileProvider
from ..providers.transit import TransitPlanner
from ..human_schema import HumanInputRequest


# 工具参数也是模型的能力说明；禁止额外字段和隐式类型转换，未知信息不能编造，由 Agent 判断是否确认。
class CityInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    name: str = Field(default="", max_length=40, description="城市中文名或拼音；留空查看部分支持城市")


class SearchInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    city_id: str = Field(min_length=1, max_length=40, description="从 list_cities 结果取得的真实城市 ID，保留前导零；缺少城市时先通过 request_human_input 的 text 输入框让用户填写城市名，禁止假定城市")
    keyword: str = Field(min_length=1, max_length=100, pattern=r"\S", description="公交线路、地铁线路、站点或地点名称；缺少时先通过 request_human_input 追问")


class RouteInput(BaseModel):
    # 同城规划只接收名称和已确认的地址提示，真实坐标由交通服务解析并校验。
    model_config = ConfigDict(extra="forbid", strict=True)
    city: str = Field(min_length=1, max_length=40, pattern=r"\S", description="已确认的城市中文名；必须来自用户当前或历史消息的明确表述或 HITL 卡片输入，缺少时先通过 request_human_input 的 text 输入框让用户填写城市名，禁止假定或默认城市")
    origin: str = Field(min_length=1, max_length=100, pattern=r"\S", description="用户已给的起点名称或地址，不传坐标；已有名称直接查询，不要求区或街道；确实缺名称才追问，有真实候选用选择")
    destination: str = Field(min_length=1, max_length=100, pattern=r"\S", description="用户已给的终点名称或地址，不传坐标；已有名称直接查询，不要求区或街道；确实缺名称才追问，有真实候选用选择")
    preference: Literal["recommended", "fewer_transfers", "less_walking", "fastest"] = Field(
        default="recommended", description="推荐、少换乘、少步行，或按已返回候选的耗时排序")
    origin_address: str = Field(default="", max_length=160, description="用户确认的起点候选地址，用于同名地点消歧；未确认时留空")
    destination_address: str = Field(default="", max_length=160, description="用户确认的终点候选地址，用于同名地点消歧；未确认时留空")


class NearbyInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    city: str = Field(default="", max_length=40, description="用户确认的城市；本轮授权定位时可由服务端解析")
    place: str = Field(default="", max_length=100, description="用户明确指定地点；留空使用本轮位置。无位置时提示点击定位查附近或填写城市地点")
    place_address: str = Field(default="", max_length=160, description="用户确认的候选地址，用于消歧")
    limit: int = Field(default=5, ge=1, le=20)


class LineInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    city: str = Field(min_length=1, max_length=40, pattern=r"\S")
    line: str = Field(min_length=1, max_length=100, pattern=r"\S", description="用户要查的线路名称，不传内部 ID")
    direction: str = Field(default="", max_length=100, description="用户确认的开往终点名；缺少时返回真实候选，须用卡片选择")


class BusInput(LineInput):
    station: str = Field(min_length=1, max_length=160, pattern=r"\S", description="用户确认的候车站名；不得自行生成站序")


def create_tools(provider: ChelaileProvider, map_provider=None, map_budget_seconds=20):
    planner = TransitPlanner(provider, map_provider, map_budget_seconds)
    # 人机交互是结构化工具意图，是否调用由 Agent 判断，副作用由图管理。
    @tool(args_schema=CityInput)
    async def list_cities(name: str = "") -> dict:
        """查询支持的城市及真实城市 ID。缺少用户城市时通过 request_human_input 的 text 输入框让用户填写城市名，再用本工具核对支持城市；不得假定用户城市。"""
        return await provider.list_cities(name)

    @tool(args_schema=SearchInput)
    async def search_transit(city_id: str, keyword: str) -> dict:
        """搜索指定城市的公交/地铁线路、站点和地点；不提供实时到站或路线规划。城市 ID 必须来自 list_cities；缺少城市时先通过 request_human_input 的 text 输入框让用户填写城市名，禁止假定城市。"""
        return await provider.search(city_id, keyword)

    @tool(args_schema=RouteInput)
    async def plan_transit_route(city: str, origin: str, destination: str, preference: str = "recommended",
                                 origin_address: str = "", destination_address: str = "") -> dict:
        """规划当前出发、同城公交和地铁路线。自动核验城市、搜索起终点、取得 GCJ-02 坐标后查询真实路线。

        城市必须由用户明确提供或通过 HITL 卡片的 text 输入框填写，起点和终点来自用户已给的名称即可先检索。不要把坐标或精确地址未核验当成名称缺失。
        缺少任何必要信息时不要调用本工具，必须先调用 request_human_input 用卡片追问，禁止假定城市、起终点或默认城市。
        同名地点返回真实候选后，必须用卡片让用户选择，禁止擅自选择。不需要先调用城市/搜索工具。
        返回最多三条方案，含耗时秒数、步行米数、换乘次数、线路和上下车站。不支持未来时刻或实时到站保证。
        """
        return await planner.plan_route(city, origin, destination, preference, origin_address, destination_address)

    @tool(args_schema=RouteInput)
    async def plan_map_route(city: str, origin: str, destination: str, preference: str = "recommended",
                             origin_address: str = "", destination_address: str = "") -> dict:
        """直接用腾讯地图核验地点并规划当前同城公交地铁。

        仅接受已由用户确认的同城、当前出发需求；缺少城市、起点或终点时先调用 request_human_input 用卡片追问，禁止假定城市。不支持跨城或未来班次。地点重名时必须请求用户确认。
        """
        async with asyncio.timeout(map_budget_seconds):
            return await map_provider.plan_route(city, origin, destination, preference, origin_address, destination_address)

    @tool(args_schema=HumanInputRequest)
    async def request_human_input(question: str, card: dict) -> dict:
        """需要用户补充、选择或确认时发起人机交互；由你决定是否需要及所需字段。

        任何继续任务必需的确认信息缺失（如城市、起点、终点、同名地点地址确认）时，必须用本工具发卡片，不能用普通文本追问，不能假定城市或自行补默认值。
        用结构化 question 和 card 描述本次问题。字段 key、标签、类型、选项、必填与默认值均按实际需求生成。
        支持 text、single_select、multi_select 和条件显示。尽量让用户做选择而不是填空：同名地点/地址、路线偏好等有真实候选时优先使用 single_select 或 multi_select（地点/地址来自工具返回候选，路线偏好用单选）；每个选择控件自带 placeholder 为“其他”的输入框，不再添加重复其他选项或说明字段。城市字段使用 text 让用户输入城市名，不提供固定城市选项；仅当无法枚举时才用 text 并给出 placeholder。城市等未确认字段不要设置默认值。
        只问继续任务所必需的信息，不附加固定偏好表单。信息足够时直接使用业务工具或回答，不调用本工具。调用时不要同时执行其他业务工具。
        """
        return {"status": "waiting_for_user"}

    @tool(args_schema=NearbyInput)
    async def nearby_stops(city: str = "", place: str = "", place_address: str = "", limit: int = 5) -> dict:
        """查询本人当前位置或指定城市地点附近的站点、线路和来车摘要。本人位置由请求上下文取得，禁止模型传坐标。
        无授权位置时引导点击“定位查附近”或用卡片填写城市地点；用户明确地点优先。候选歧义必须用卡片确认。
        """
        return await provider.nearby_stops(city, place, place_address, limit)

    @tool(args_schema=LineInput)
    async def line_detail(city: str, line: str, direction: str = "") -> dict:
        """查询公交线路详情：方向、有序站点、首末班、票价和车辆。内部核验城市与线路，不必先查城市或搜索。
        缺方向时先取得候选，再用卡片让用户选择开往终点；地铁或失效线路可能无详情。
        """
        return await provider.line_detail(city, line, direction)

    @tool(args_schema=BusInput)
    async def nearest_bus(city: str, line: str, station: str, direction: str = "") -> dict:
        """查询指定方向、候车站最近来车及本次预计到站，不需要定位。内部核验真实线路和站序。
        needs_clarification 时使用卡片确认方向、站名。无车辆不表示停运；无 ETA 时说明未知，不用路线估时冒充到站。
        """
        return await provider.nearest_bus(city, line, station, direction)

    tools = [list_cities, search_transit, plan_transit_route, request_human_input, nearby_stops, line_detail, nearest_bus]
    if map_provider is not None:
        tools.append(plan_map_route)
    return tools
