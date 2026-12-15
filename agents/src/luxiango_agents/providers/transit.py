"""交通规划组合：优先已有交通接口，缺覆盖或地点时用地图，再由图安排联网补充。"""
import asyncio

from ..errors import ChatError


class TransitPlanner:
    def __init__(self, primary, maps=None, budget_seconds=20):
        self.primary, self.maps, self.budget_seconds = primary, maps, budget_seconds

    async def plan_route(self, *args, **kwargs):
        try:
            original = await self.primary.plan_route(*args, **kwargs)
        except ChatError as exc:
            if exc.code != "TRANSIT_UNAVAILABLE" or self.maps is None:
                raise
            original = {"status": "unavailable", "message": "暂时无法查询公共交通路线。"}
        retry = original.get("status") in {"no_coverage", "empty", "no_routes", "unavailable"} or original.get("reason") == "place_not_found"
        if not retry or self.maps is None:
            return original
        try:
            async with asyncio.timeout(self.budget_seconds):
                value = await self.maps.plan_route(*args, **kwargs)
        except (ChatError, TimeoutError) as exc:
            if isinstance(exc, ChatError) and exc.code == "INVALID_TOOL_CALL":
                raise
            # 地图不可用时保留最初查询结果，继续由已有网页兜底流程处理。
            return {**original, "map_fallback": "unavailable"}
        return {**value, "primary_status": original["status"], "primary_reason": original.get("reason", ""),
                "supplemental_search": value.get("status") == "ok"}
