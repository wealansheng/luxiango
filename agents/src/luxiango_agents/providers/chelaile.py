import asyncio
import json
from typing import Any

import httpx

from ..errors import ChatError
from .routing import STRATEGIES, normalize_plans, normalized, resolve_place


class ChelaileProvider:
    def __init__(self, client: httpx.AsyncClient):
        self.client = client

    async def _get(self, path: str, params: dict[str, str]) -> dict[str, Any]:
        try:
            async with self.client.stream("GET", path, params=params) as response:
                response.raise_for_status()
                body = bytearray()
                async for chunk in response.aiter_bytes():
                    body.extend(chunk)
                    if len(body) > 1_048_576:
                        raise ValueError("response exceeds provider budget")
                result = json.loads(body)
                if not isinstance(result, dict) or "error" in result:
                    raise ValueError("invalid provider response")
                return result
        except (httpx.HTTPError, ValueError, UnicodeError) as exc:
            raise ChatError("TRANSIT_UNAVAILABLE", "交通服务暂时不可用，请稍后重试。") from exc

    async def list_cities(self, name: str = "") -> dict[str, Any]:
        data = await self._get("/v1/cities", {"hot_only": "false"})
        cities = data.get("cities")
        if not isinstance(cities, list) or any(
            not isinstance(city, dict) or not isinstance(city.get("cityId"), str)
            or not isinstance(city.get("cityName"), str) for city in cities
        ):
            raise ChatError("TRANSIT_UNAVAILABLE", "交通服务返回的城市数据不完整。")
        matched = [city for city in cities if not name or name in city["cityName"]
                   or name.lower() in str(city.get("pinyin", "")).lower()]
        return {"cities": matched[:20], "total_matches": len(matched),
                "source": data.get("origin"), "updated_at": data.get("updatedAt")}

    async def search(self, city_id: str, keyword: str) -> dict[str, Any]:
        cities = await self._get("/v1/cities", {"hot_only": "false"})
        if not isinstance(cities.get("cities"), list):
            raise ChatError("TRANSIT_UNAVAILABLE", "交通服务返回的城市数据不完整。")
        if not any(isinstance(city, dict) and city.get("cityId") == city_id for city in cities["cities"]):
            raise ChatError("INVALID_TOOL_CALL", "无法确认该城市，请提供支持查询的城市名称。")
        data = await self._get("/v1/search", {"city_id": city_id, "keyword": keyword})
        if any(not isinstance(data.get(key), list) for key in ("lines", "stations", "pois")):
            raise ChatError("TRANSIT_UNAVAILABLE", "交通服务返回的搜索数据不完整。")
        fields = {
            "lines": ("name", "lineNo", "lineId", "direction", "startSn", "endSn", "isSubway"),
            "stations": ("sId", "sn", "lat", "lng", "gpsType", "isSubway"),
            "pois": ("name", "address", "district", "lat", "lng", "gpsType"),
        }
        def lean(key: str) -> list[dict]:
            result = []
            for item in data[key][:8]:
                if not isinstance(item, dict):
                    raise ChatError("TRANSIT_UNAVAILABLE", "交通服务返回的搜索数据不完整。")
                result.append({field: value[:300] if isinstance(value, str) else value
                               for field in fields[key] if (value := item.get(field)) is not None
                               and isinstance(value, (str, int, float, bool))})
            return result
        return {"city_id": city_id, "keyword": keyword,
                **{key: lean(key) for key in fields}}

    async def plan_route(self, city: str, origin: str, destination: str, preference: str = "recommended",
                         origin_address: str = "", destination_address: str = "") -> dict[str, Any]:
        city, origin, destination = city.strip(), origin.strip(), destination.strip()
        if preference not in STRATEGIES:
            raise ChatError("INVALID_TOOL_CALL", "不支持该路线偏好。")
        data = await self._get("/v1/cities", {"hot_only": "false"})
        cities = data.get("cities")
        if not isinstance(cities, list) or any(not isinstance(item, dict)
                or not isinstance(item.get("cityId"), str) or not isinstance(item.get("cityName"), str)
                for item in cities):
            raise ChatError("TRANSIT_UNAVAILABLE", "交通服务返回的城市数据不完整。")
        key = normalized(city.removesuffix("市"))
        matches = [item for item in cities if key and key in normalized(item["cityName"].removesuffix("市"))]
        exact = [item for item in matches if key == normalized(item["cityName"].removesuffix("市"))]
        if exact:
            matches = exact
        if len(matches) != 1:
            return {"status": "needs_clarification", "field": "city",
                    "message": "请确认一个支持查询的城市；当前只支持同一城市内的公交和地铁规划。",
                    "candidates": [{"name": item["cityName"]} for item in matches[:5]]}
        city_id = matches[0]["cityId"]
        starts, ends = await asyncio.gather(
            self._get("/v1/search", {"city_id": city_id, "keyword": origin}),
            self._get("/v1/search", {"city_id": city_id, "keyword": destination}),
        )
        start = resolve_place(starts, origin, origin_address, "origin")
        if start["status"] != "resolved":
            return {**start, "city": matches[0]["cityName"]}
        end = resolve_place(ends, destination, destination_address, "destination")
        if end["status"] != "resolved":
            return {**end, "city": matches[0]["cityName"]}
        start, end = start["place"], end["place"]
        if start["lat"] == end["lat"] and start["lng"] == end["lng"]:
            return {"status": "same_place", "message": "起终点是同一地点，不需要乘坐公共交通。",
                    "origin": start, "destination": end, "plans": []}
        route = await self._get("/v1/transit/plan", {
            "city_id": city_id, "origin_name": start["name"], "origin_lat": str(start["lat"]),
            "origin_lng": str(start["lng"]), "dest_name": end["name"], "dest_lat": str(end["lat"]),
            "dest_lng": str(end["lng"]), "strategy": STRATEGIES[preference],
        })
        return {"city": matches[0]["cityName"], "city_id": city_id,
                **normalize_plans(route, start, end, preference)}
