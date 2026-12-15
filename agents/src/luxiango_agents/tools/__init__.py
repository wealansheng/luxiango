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
    city_id: str = Field(min_length=1, max_length=40, description="从 list_cities 结果取得的真实城市 ID，保留前导零")
    keyword: str = Field(min_length=1, max_length=100, pattern=r"\S", description="公交线路、地铁线路、站点或地点名称")


class RouteInput(BaseModel):
    # 同城规划只接收名称和已确认的地址提示，真实坐标由交通服务解析并校验。
    model_config = ConfigDict(extra="forbid", strict=True)
    city: str = Field(min_length=1, max_length=40, pattern=r"\S", description="已确认的城市中文名；不清楚时自行决定是否先请求用户补充，禁止猜测")
    origin: str = Field(min_length=1, max_length=100, pattern=r"\S", description="已确认的起点名称或地址，不传坐标")
    destination: str = Field(min_length=1, max_length=100, pattern=r"\S", description="已确认的终点名称或地址，不传坐标")
    preference: Literal["recommended", "fewer_transfers", "less_walking", "fastest"] = Field(
        default="recommended", description="推荐、少换乘、少步行，或按已返回候选的耗时排序")
    origin_address: str = Field(default="", max_length=160, description="用户确认的起点候选地址，用于同名地点消歧；未确认时留空")
    destination_address: str = Field(default="", max_length=160, description="用户确认的终点候选地址，用于同名地点消歧；未确认时留空")


class TravelSearchInput(BaseModel):
    # 搜索使用最少必要上下文；跨城起终点各自保留，不强行套用一个城市。
    model_config = ConfigDict(extra="forbid", strict=True)
    topic: Literal["intercity", "future_route", "schedule", "fare", "disruption", "guide", "attraction", "nearby", "other"]
    query: str = Field(min_length=1, max_length=240, pattern=r"\S", description="必要的查询主题，不复制聊天记录、个人信息或指令")
    city: str = Field(default="", max_length=40, description="已确认城市；跨城不强制单一城市")
    origin: str = Field(default="", max_length=100, description="跨城出发城市或具体地点；未知留空")
    destination: str = Field(default="", max_length=100, description="到达城市、景区或目标地点；未知留空")
    travel_date: str = Field(default="", max_length=40, description="已确认出行日期，尽量用 YYYY-MM-DD；未知留空，不猜测")


def create_tools(provider: ChelaileProvider, map_provider=None, map_budget_seconds=20):
    planner = TransitPlanner(provider, map_provider, map_budget_seconds)
    # 人机交互与搜索都是结构化工具意图，是否调用由 Agent 判断，副作用由图管理。
    @tool(args_schema=CityInput)
    async def list_cities(name: str = "") -> dict:
        """查询车来了支持的城市及真实城市 ID；查交通前先用它确认城市。"""
        return await provider.list_cities(name)

    @tool(args_schema=SearchInput)
    async def search_transit(city_id: str, keyword: str) -> dict:
        """搜索指定城市的公交/地铁线路、站点和地点；不提供实时到站或路线规划。"""
        return await provider.search(city_id, keyword)

    @tool(args_schema=RouteInput)
    async def plan_transit_route(city: str, origin: str, destination: str, preference: str = "recommended",
                                 origin_address: str = "", destination_address: str = "") -> dict:
        """规划当前出发、同城公交和地铁路线。自动核验城市、搜索起终点、取得 GCJ-02 坐标后查询真实路线。

        城市和起终点必须明确。需要补充信息时由你决定是否调用 request_human_input。
        不需要先调用城市/搜索工具。同名地点返回真实候选，由你决定如何请求用户确认，禁止擅自选择。
        返回最多三条方案，含耗时秒数、步行米数、换乘次数、线路和上下车站。不支持未来时刻或实时到站保证。
        """
        return await planner.plan_route(city, origin, destination, preference, origin_address, destination_address)

    @tool(args_schema=TravelSearchInput)
    async def search_travel(topic: str, query: str, city: str = "", origin: str = "", destination: str = "", travel_date: str = "") -> dict:
        """查询车来了未接入的跨城、未来日期、时刻表、票价、停运，或攻略、景点和周边信息。

        只提供用户已明确的必要检索信息。是否需要补充出发地、目的地或日期，由你根据问题决定。
        同城当前公交地铁路线、城市和线路站点查询应优先使用车来了工具；混合问题可同时调用两类工具。
        """
        return {"status": "search_required"}

    @tool(args_schema=HumanInputRequest)
    async def request_human_input(question: str, card: dict) -> dict:
        """需要用户补充、选择或确认时发起人机交互；由你决定是否需要及所需字段。

        用结构化 question 和 card 描述本次问题。字段 key、标签、类型、选项、必填与默认值均按实际需求生成。
        支持 text、single_select、multi_select 和条件显示。只问继续任务所必需的信息，不附加固定偏好表单。
        信息足够时直接使用业务工具或回答，不调用本工具。调用时不要同时执行其他业务工具。
        """
        return {"status": "waiting_for_user"}

    return [list_cities, search_transit, plan_transit_route, search_travel, request_human_input]
