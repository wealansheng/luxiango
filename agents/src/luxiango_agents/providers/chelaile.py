import asyncio
import json
from datetime import datetime, timezone
from typing import Any

import httpx

from ..errors import ChatError
from .routing import STRATEGIES, normalize_plans, normalized, resolve_place
from ..location import Location, executing_location, wgs_point


class ChelaileProvider:
    # 内置交通能力与展示字段归一化；模型不直接接触原始上游响应。
    def __init__(self, client: httpx.AsyncClient):
        self.client = client

    async def _get(self, path: str, params: dict[str, str]) -> dict[str, Any]:
        if hasattr(self.client, "query"):
            return await self.client.query(path, params)
        # 分块读取并限制响应体大小，不依赖上游提供正确的 Content-Length。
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
            # 用稳定业务错误隐藏网络和解析细节，地图兜底由规划组合层决定。
            raise ChatError("TRANSIT_UNAVAILABLE", "交通服务暂时不可用，请稍后重试。") from exc

    async def list_cities(self, name: str = "") -> dict[str, Any]:
        # 城市 ID 保留上游字符串形式（含前导零），不能转换成数字或由模型猜测。
        data = await self._get("/v1/cities", {"hot_only": "false"})
        cities = data.get("cities")
        if not isinstance(cities, list) or any(
            not isinstance(city, dict) or not isinstance(city.get("cityId"), str)
            or not isinstance(city.get("cityName"), str) for city in cities
        ):
            raise ChatError("TRANSIT_UNAVAILABLE", "交通服务返回的城市数据不完整。")
        matched = [city for city in cities if not name or name in city["cityName"]
                   or name.lower() in str(city.get("pinyin", "")).lower()]
        return {"status": "ok" if matched else "no_coverage", "cities": matched[:20], "total_matches": len(matched),
                "source": data.get("origin"), "updated_at": data.get("updatedAt")}

    async def search(self, city_id: str, keyword: str) -> dict[str, Any]:
        # 先验证城市 ID 来自真实城市列表，避免把模型生成的 ID 直接传给上游。
        cities = await self._get("/v1/cities", {"hot_only": "false"})
        if not isinstance(cities.get("cities"), list):
            raise ChatError("TRANSIT_UNAVAILABLE", "交通服务返回的城市数据不完整。")
        if not any(isinstance(city, dict) and city.get("cityId") == city_id for city in cities["cities"]):
            raise ChatError("INVALID_TOOL_CALL", "城市 ID 无效，请先核验真实城市 ID。")
        data = await self._get("/v1/search", {"city_id": city_id, "keyword": keyword})
        if any(not isinstance(data.get(key), list) for key in ("lines", "stations", "pois")):
            raise ChatError("TRANSIT_UNAVAILABLE", "交通服务返回的搜索数据不完整。")
        # 每类最多八项，只保留后续展示和规划需要的字段，减少模型上下文体积。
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
        city_name = next((item.get("cityName", "") for item in cities["cities"] if item.get("cityId") == city_id), "")
        return {"status": "ok" if any(data[key] for key in fields) else "empty", "city_id": city_id, "city": city_name, "keyword": keyword,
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
            # 优先精确城市名，避免“上海”之类明确输入被较宽泛的包含匹配干扰。
            matches = exact
        if not matches:
            # 已给出城市但服务无覆盖属于能力边界，不应反复让用户重新填写城市。
            return {"status": "no_coverage", "message": "暂时未查到该城市的有效路线。", "city": city}
        if len(matches) != 1:
            return {"status": "needs_clarification", "field": "city",
                    "message": "请确认一个支持查询的城市；当前只支持同一城市内的公交和地铁规划。",
                    "candidates": [{"name": item["cityName"]} for item in matches[:5]]}
        city_id = matches[0]["cityId"]
        # 两端地点独立解析，可以并行查询；坐标仅采信经过 resolve_place 核验的结果。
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
            # 同一地点是正常结果，无需请求路线接口。
            return {"status": "same_place", "message": "起终点是同一地点，不需要乘坐公共交通。",
                    "origin": start, "destination": end, "plans": []}
        route = await self._get("/v1/transit/plan", {
            "city_id": city_id, "origin_name": start["name"], "origin_lat": str(start["lat"]),
            "origin_lng": str(start["lng"]), "dest_name": end["name"], "dest_lat": str(end["lat"]),
            "dest_lng": str(end["lng"]), "strategy": STRATEGIES[preference],
        })
        return {"city": matches[0]["cityName"], "city_id": city_id,
                **normalize_plans(route, start, end, preference)}

    async def _city(self, name):
        data = await self._get("/v1/cities", {})
        key = normalized(name.removesuffix("市"))
        matches = [c for c in data["cities"] if key and normalized(c["cityName"].removesuffix("市")) == key]
        if len(matches) == 1:
            return matches[0]
        return {"status": "needs_clarification" if not key else "no_coverage", "field": "city",
                "message": "请填写查询城市。" if not key else "该城市暂无交通覆盖。"}

    @staticmethod
    def _choose(items, field, message):
        return {"status": "needs_clarification", "field": field, "message": message, "candidates": items[:8]}

    async def nearby_stops(self, city="", place="", place_address="", limit=5):
        lat = lng = None
        source = "specified_place" if place.strip() else "current_location"
        if not place.strip():
            try:
                location = Location.model_validate(executing_location.get() or {})
            except ValueError:
                return self._choose([], "location", "请点击“定位查附近”，或填写城市和地点。")
            lat, lng = location.latitude, location.longitude
            try:
                resolved = (await self._get("/v1/reverse-geocode", {"lat": str(lat), "lng": str(lng)})).get("city", "")
            except ChatError:
                resolved = ""
            if isinstance(resolved, str) and resolved.strip():
                if city.strip() and normalized(city.removesuffix("市")) != normalized(resolved.removesuffix("市")):
                    return self._choose([{"name": resolved}], "city", "当前位置与填写城市不一致，请确认当前位置城市，或输入要查的城市和地点。")
                city = resolved
        selected = await self._city(city.strip())
        if "status" in selected:
            return selected
        if place.strip():
            data = await self._get("/v1/search", {"city_id": selected["cityId"], "keyword": place.strip()})
            candidates = []
            for item in [*data.get("pois", []), *data.get("stations", [])]:
                name, address = item.get("name") or item.get("sn", ""), item.get("address", "")
                if not name or place_address and normalized(address) != normalized(place_address):
                    continue
                if normalized(place) not in normalized(name + address) and normalized(name) not in normalized(place):
                    continue
                try:
                    point = wgs_point(item.get("lat"), item.get("lng"), item.get("gpsType"))
                except (ValueError, TypeError):
                    continue
                candidates.append({"name": name, "address": address, "point": point})
            exact = [c for c in candidates if normalized(c["name"]) == normalized(place)]
            candidates = exact or candidates
            unique = {(*c["point"], c["name"]): c for c in candidates}
            candidates = list(unique.values())
            if len(candidates) != 1:
                return self._choose([{k: c[k] for k in ("name", "address")} for c in candidates], "place", "请选择具体地点，或补充完整地址。")
            lat, lng = candidates[0]["point"]
        data = await self._get("/v1/stops/nearby", {"city_id": selected["cityId"], "lat": str(lat), "lng": str(lng), "limit": str(limit)})
        return {"status": "ok" if data.get("stops") else "empty", "city": selected["cityName"],
                "query_center": place.strip() or "当前位置", "location_source": source,
                "queried_at": datetime.now(timezone.utc).isoformat(), **data}

    async def _line(self, city, line, direction):
        selected = await self._city(city.strip())
        if "status" in selected:
            return selected, None
        data = await self._get("/v1/search", {"city_id": selected["cityId"], "keyword": line.strip()})
        lines = data.get("lines", [])
        key = normalized(line).removesuffix("路")
        exact = [l for l in lines if normalized(l.get("name", "")).removesuffix("路") == key]
        lines = exact or [l for l in lines if key and key in normalized(l.get("name", "")).removesuffix("路")]
        candidates = []
        for item in lines:
            for d in item.get("directions") or [item]:
                if d.get("lineId") and (not direction or normalized(direction) == normalized(d.get("endSn", ""))):
                    candidates.append({"name": item.get("name", ""), **d})
        candidates = list({c["lineId"]: c for c in candidates}.values())
        if len(candidates) != 1:
            return self._choose([{k: c.get(k, "") for k in ("name", "startSn", "endSn")} for c in candidates],
                                "direction", "请选择线路和开往的终点；没有候选时请补充准确线路名称。"), None
        detail = await self._get("/v1/lines/detail", {"city_id": selected["cityId"], "line_id": candidates[0]["lineId"]})
        if not detail.get("stations"):
            return {"status": "empty", "message": "该线路暂无可用公交详情，可能为地铁或已失效线路。"}, None
        return {"city": selected["cityName"], "city_id": selected["cityId"], **detail}, candidates[0]["lineId"]

    async def line_detail(self, city, line, direction=""):
        data, line_id = await self._line(city, line, direction)
        return {**data, **({"status": "ok", "queried_at": datetime.now(timezone.utc).isoformat()} if line_id else {})}

    async def nearest_bus(self, city, line, station, direction=""):
        data, line_id = await self._line(city, line, direction)
        if line_id is None:
            return data
        matches = [s for s in data["stations"] if normalized(s.get("sn", "")) == normalized(station)
                   or normalized(f'{s.get("sn", "")}（第{s.get("order")}站）') == normalized(station)]
        if len(matches) != 1:
            options = matches or data["stations"]
            return self._choose([{"name": f'{s.get("sn", "")}（第{s.get("order")}站）'} for s in options[:8]], "station", "请确认该方向上的候车站名。")
        stop = matches[0]
        order = stop.get("order")
        if isinstance(order, bool) or not isinstance(order, int) or order < 0:
            raise ChatError("TRANSIT_UNAVAILABLE", "无法核验候车站序，请稍后重试。")
        result = await self._get("/v1/lines/buses", {"city_id": data["city_id"], "line_id": line_id,
                                  "target_order": str(order), "station_name": stop["sn"]})
        buses = result.get("buses", [])
        return {"status": "ok" if buses else "no_buses", "city": data["city"], "line": data["line"], "station": stop["sn"],
                "queried_at": datetime.now(timezone.utc).isoformat(), "buses": buses,
                "note": "到站时间为本次预测；无车辆不代表停运，缺少 ETA 时无法确认到站时间。"}
