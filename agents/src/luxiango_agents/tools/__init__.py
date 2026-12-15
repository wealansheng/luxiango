from typing import Literal

from langchain_core.tools import tool
from pydantic import BaseModel, ConfigDict, Field

from ..providers.chelaile import ChelaileProvider


class CityInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    name: str = Field(default="", max_length=40, description="城市中文名或拼音；留空查看部分支持城市")


class SearchInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    city_id: str = Field(min_length=1, max_length=40, description="从 list_cities 结果取得的真实城市 ID，保留前导零")
    keyword: str = Field(min_length=1, max_length=100, pattern=r"\S", description="公交线路、地铁线路、站点或地点名称")


class RouteInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    city: str = Field(default="", max_length=40, description="用户已明确的城市中文名；未知时留空，由人机交互收集，禁止猜测")
    origin: str = Field(default="", max_length=100, description="用户已明确的起点名称或地址；未知时留空，不传坐标")
    destination: str = Field(default="", max_length=100, description="用户已明确的终点名称或地址；未知时留空，不传坐标")
    preference: Literal["recommended", "fewer_transfers", "less_walking", "fastest"] = Field(
        default="recommended", description="推荐、少换乘、少步行，或按已返回候选的耗时排序")
    origin_address: str = Field(default="", max_length=160, description="用户确认的起点候选地址，用于同名地点消歧；未确认时留空")
    destination_address: str = Field(default="", max_length=160, description="用户确认的终点候选地址，用于同名地点消歧；未确认时留空")


def create_tools(provider: ChelaileProvider):
    @tool(args_schema=CityInput)
    async def list_cities(name: str = "") -> dict:
        """查询车来了支持的城市及真实城市 ID；查交通前先用它确认城市。"""
        return await provider.list_cities(name)

    @tool(args_schema=SearchInput)
    async def search_transit(city_id: str, keyword: str) -> dict:
        """搜索指定城市的公交/地铁线路、站点和地点；不提供实时到站或路线规划。"""
        return await provider.search(city_id, keyword)

    @tool(args_schema=RouteInput)
    async def plan_transit_route(city: str = "", origin: str = "", destination: str = "", preference: str = "recommended",
                                 origin_address: str = "", destination_address: str = "") -> dict:
        """规划当前出发、同城公交和地铁路线。自动核验城市、搜索起终点、取得 GCJ-02 坐标后查询真实路线。

        用户要求规划时直接调用，即使缺少城市、起点或终点也要调用并将未知字段留空；图会暂停等待人类补充。
        不需要先调用城市/搜索工具。同名地点会暂停并等待用户确认，不得猜测地点或坐标。
        返回最多三条方案，含耗时秒数、步行米数、换乘次数、线路和上下车站。不支持未来时刻或实时到站保证。
        """
        return await provider.plan_route(city, origin, destination, preference, origin_address, destination_address)

    return [list_cities, search_transit, plan_transit_route]
