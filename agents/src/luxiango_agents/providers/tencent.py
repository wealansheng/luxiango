"""腾讯地图服务端适配：城市内解析地点并计算公交换乘，密钥不交给模型或前端。"""
import asyncio
import json
import logging
import re
import time
from datetime import UTC, datetime

import httpx

from ..errors import ChatError
from ..usage import record_tencent_api
from .routing import normalized, number, resolve_place, text


class QuerySecretFilter(logging.Filter):
    def filter(self, record):
        # httpx 的 INFO 请求日志包含 URL；腾讯 key 位于查询串，必须在日志生成时脱敏。
        record.msg = re.sub(r'([?&](?:key|sig)=)[^&\s\"\']+', r'\1[REDACTED]', record.getMessage())
        record.args = ()
        return True


logging.getLogger("httpx").addFilter(QuerySecretFilter())
logger = logging.getLogger("luxiango.maps")

POLICIES = {"recommended": "RECOMMEND", "fewer_transfers": "LEAST_TRANSFER",
            "less_walking": "LEAST_WALKING", "fastest": "LEAST_TIME"}


class TencentMapProvider:
    def __init__(self, client: httpx.AsyncClient, key: str):
        self.client, self._key = client, key
        self._observations = {}

    def _observe(self, operation, status, *, provider_code=None, http_status=None):
        value = {"status": status, "checked_at": datetime.now(UTC).isoformat()}
        if type(provider_code) is int:
            value["provider_code"] = provider_code
        if type(http_status) is int:
            value["http_status"] = http_status
        self._observations[operation] = (time.monotonic(), value)

    def health(self) -> dict:
        # A cached observation never consumes API quota or exposes a request URL/key.
        now = time.monotonic()
        endpoints = {}
        for operation in ("place_search", "transit"):
            observation = self._observations.get(operation)
            # 超过 15 分钟的旧结果不再展示状态码或时间，避免把过期状态误读为近期调用。
            endpoints[operation] = (dict(observation[1]) if observation and now - observation[0] <= 900
                                    else {"status": "not_checked"})
        statuses = {item["status"] for item in endpoints.values()}
        status = next((candidate for candidate in ("quota_exceeded", "unavailable", "not_checked") if candidate in statuses), "ok")
        result = {"status": status, "endpoints": endpoints}
        checked = [item["checked_at"] for item in endpoints.values() if "checked_at" in item]
        if checked:
            result["checked_at"] = max(checked)
        return result

    async def _get(self, path: str, params: dict) -> dict:
        operation = "place_search" if path == "/ws/place/v1/search" else "transit"
        record_tencent_api(operation)
        http_status = None
        try:
            async with self.client.stream("GET", path, params={**params, "key": self._key, "output": "json"}) as response:
                http_status = response.status_code
                response.raise_for_status()
                body = bytearray()
                async for chunk in response.aiter_bytes():
                    body.extend(chunk)
                    if len(body) > 1024 * 1024:
                        raise ValueError("Response too large")
            data = json.loads(body)
            code = data.get("status") if isinstance(data, dict) else None
            logger.info("tencent_request operation=%s status=%s", path, code if type(code) is int else "invalid")
            if code == 121:
                self._observe(operation, "quota_exceeded", provider_code=code, http_status=http_status)
                logger.warning("tencent_quota_exceeded operation=%s code=121", path)
                raise ChatError("MAP_QUOTA_EXCEEDED", "地图服务今日调用额度已用尽，暂时无法规划路线。请稍后重试。")
            if not isinstance(data, dict) or type(data.get("status")) is not int or data["status"] != 0:
                self._observe(operation, "unavailable", provider_code=code, http_status=http_status)
                raise ValueError("Invalid map response")
            self._observe(operation, "ok", provider_code=code, http_status=http_status)
            return data
        except (httpx.HTTPError, ValueError) as exc:
            # Preserve provider errors already recorded above, including the numeric diagnostic code.
            if not isinstance(exc, ValueError) or "code" not in locals() or type(code) is not int:
                self._observe(operation, "unavailable", http_status=http_status)
            # 不复制供应商响应、URL 或鉴权错误文本到公开异常。
            raise ChatError("MAP_UNAVAILABLE", "暂时无法完成地图查询，请稍后重试。") from exc

    async def resolve(self, city: str, query: str, address: str, field: str) -> dict:
        # 地址提示用于本地核对，关键词超出官方 96 字节上限时截断，禁止跨城市自动扩大。
        keyword = query.encode("utf-8")[:96].decode("utf-8", errors="ignore")
        data = await self._get("/ws/place/v1/search", {"keyword": keyword, "boundary": f"region({city},0)", "page_size": 20})
        if not isinstance(data.get("data"), list):
            raise ChatError("MAP_UNAVAILABLE", "暂时无法解析查询地点，请稍后重试。")
        places = []
        for item in data["data"]:
            if not isinstance(item, dict) or item.get("type") not in (0, 1, 2):
                continue
            location, region = item.get("location"), item.get("ad_info")
            if not isinstance(location, dict) or not isinstance(region, dict):
                continue
            region_city = text(region.get("city")) or text(region.get("district"))
            if normalized(region_city.removesuffix("市")) != normalized(city.removesuffix("市")):
                continue
            places.append({"name": item.get("title"), "address": item.get("address"), "district": region.get("district"),
                           "lat": location.get("lat"), "lng": location.get("lng"), "gpsType": "gcj"})
        # 复用唯一候选与真实地址消歧；多候选不得按搜索排名擅自选择。
        return resolve_place({"pois": places, "stations": []}, query, address, field)

    async def plan_route(self, city, origin, destination, preference="recommended", origin_address="", destination_address=""):
        city, origin, destination = city.strip(), origin.strip(), destination.strip()
        if preference not in POLICIES or re.search(r"[(),\r\n]", city):
            raise ChatError("INVALID_TOOL_CALL", "请提供有效城市和路线偏好。")
        start, end = await asyncio.gather(self.resolve(city, origin, origin_address, "origin"),
                                          self.resolve(city, destination, destination_address, "destination"))
        for value in (start, end):
            if value["status"] != "resolved":
                return {**value, "city": city}
        start, end = start["place"], end["place"]
        if (start["lat"], start["lng"]) == (end["lat"], end["lng"]):
            return {"status": "same_place", "origin": start, "destination": end, "plans": [],
                    "message": "起终点是同一地点，不需要乘坐公共交通。"}
        data = await self._get("/ws/direction/v1/transit/", {"from": f"{start['lat']},{start['lng']}",
            "to": f"{end['lat']},{end['lng']}", "policy": POLICIES[preference]})
        return normalize_routes(data, city, start, end, preference)


def minutes(value):
    parsed = number(value)
    return parsed * 60 if parsed is not None else None


def normalize_routes(data, city, origin, destination, preference):
    result = data.get("result")
    if not isinstance(result, dict) or not isinstance(result.get("routes"), list):
        raise ChatError("MAP_UNAVAILABLE", "暂时未获得完整路线，请稍后重试。")
    plans = []
    for route in result["routes"][:10]:
        if not isinstance(route, dict) or not isinstance(route.get("steps"), list) or not 1 <= len(route["steps"]) <= 40:
            continue
        duration = minutes(route.get("duration"))
        if not duration or not 0 < duration <= 604800:
            continue
        segments = []
        for step in route["steps"]:
            if not isinstance(step, dict):
                break
            if step.get("mode") == "WALKING":
                segments.append({"type": "walking", "duration_seconds": minutes(step.get("duration")),
                                 "distance_meters": number(step.get("distance"))})
            elif step.get("mode") == "TRANSIT":
                lines = step.get("lines")
                if not isinstance(lines, list) or not lines or not isinstance(lines[0], dict):
                    break
                line = lines[0]
                geton, getoff = line.get("geton"), line.get("getoff")
                if (not isinstance(line.get("vehicle"), str) or line["vehicle"] not in {"BUS", "SUBWAY"}
                        or type(line.get("running_status")) is not int or line["running_status"] not in {300, 301, 302}
                        or not text(line.get("title")) or not isinstance(geton, dict) or not isinstance(getoff, dict)
                        or not text(geton.get("title")) or not text(getoff.get("title"))):
                    break
                count = number(line.get("station_count"))
                segments.append({"type": "metro" if line["vehicle"] == "SUBWAY" else "bus", "name": text(line["title"]),
                    "departure_stop": text(geton["title"]), "arrival_stop": text(getoff["title"]),
                    "duration_seconds": minutes(line.get("duration")), "distance_meters": number(line.get("distance")),
                    "via_stops": None, "station_count": count, "running_status": line.get("running_status"),
                    "first_service": text(line.get("start_time"), 20), "last_service": text(line.get("end_time"), 20)})
            else:
                break
        else:
            distances = [item["distance_meters"] for item in segments if item["type"] == "walking"]
            plans.append({"duration_seconds": duration, "distance_meters": number(route.get("distance")),
                "walking_distance_meters": sum(distances) if all(value is not None for value in distances) else None,
                "transfers": max(0, sum(item["type"] in {"bus", "metro"} for item in segments) - 1), "segments": segments})
    if result["routes"] and not plans:
        raise ChatError("MAP_UNAVAILABLE", "暂时未获得完整有效的公共交通路线，请稍后重试。")
    if preference == "fastest":
        plans.sort(key=lambda plan: plan["duration_seconds"])
    return {"status": "ok" if plans else "no_routes", "city": city, "origin": origin, "destination": destination,
            "preference": preference, "departure": "now", "fetched_at": datetime.now(UTC).isoformat(), "plans": plans[:3],
            "warnings": ["耗时为查询时刻的估算，不保证实时到站；请核对运营时段。"],
            "message": "" if plans else "暂时没有查到可用的公共交通路线。"}
