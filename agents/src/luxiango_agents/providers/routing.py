"""解析真实地点并归一化车来了 v2 路线数据，隔离坐标、单位和线路类型的差异。"""
import math
import re
import unicodedata
from datetime import UTC, datetime
from typing import Any

from ..errors import ChatError

# “更快”使用推荐策略获取候选后本地排序，避免其他上游策略漏掉地铁。
STRATEGIES = {"recommended": "0", "fewer_transfers": "1", "less_walking": "2", "fastest": "0"}


def normalized(value: str) -> str:
    # 统一全角、大小写和标点后比较地点名称，不修改最终展示的原始名称。
    return re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", value)).casefold()


def number(value: Any, *, positive: bool = False) -> float | None:
    # 未知、非有限数和不合法数值统一返回 None，不能把缺失距离或耗时误报为零。
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return None
    try:
        parsed = float(value)
    except (ValueError, OverflowError):
        return None
    if not math.isfinite(parsed) or parsed < 0 or (positive and parsed == 0):
        return None
    return parsed


def text(value: Any, limit: int = 160) -> str:
    return value.strip()[:limit] if isinstance(value, str) else ""


def resolve_place(data: dict, query: str, address: str, field: str) -> dict:
    """只使用明确标记为 GCJ-02 的有效坐标，不猜测坐标或将 WGS 坐标直接改标。"""
    if any(not isinstance(data.get(key), list) for key in ("pois", "stations")):
        raise ChatError("TRANSIT_UNAVAILABLE", "交通服务返回的地点数据不完整。")
    candidates = []
    seen = set()
    for source, name_key in (("pois", "name"), ("stations", "sn")):
        for item in data[source]:
            if not isinstance(item, dict) or item.get("gpsType") != "gcj":
                continue
            name = text(item.get(name_key))
            lat, lng = number(item.get("lat"), positive=True), number(item.get("lng"), positive=True)
            if not name or lat is None or lng is None or lat > 90 or lng > 180:
                continue
            key = (normalized(name), round(lat, 5), round(lng, 5))
            if key in seen:
                continue
            seen.add(key)
            candidates.append({"name": name, "address": text(item.get("address")),
                               "district": text(item.get("district")), "lat": lat, "lng": lng,
                               "coordinate_system": "gcj02", "source": source})
    if address:
        # 地址提示只能缩小真实候选范围，不能凭提示生成一个新地点。
        hint = normalized(address)
        candidates = [item for item in candidates
                      if hint in normalized(item["address"] + item["district"])]
    exact = [item for item in candidates if normalized(item["name"]) == normalized(query)]
    if exact:
        candidates = exact
    else:
        key = normalized(query)
        candidates = [item for item in candidates if key and (
            key in normalized(item["name"]) or normalized(item["name"]) in key
            or key in normalized(item["address"]))]
    if len(candidates) == 1:
        # 只有唯一匹配才继续规划；多候选交给人机确认，无匹配交给上层处理。
        return {"status": "resolved", "place": candidates[0]}
    label = "起点" if field == "origin" else "终点"
    return {"status": "needs_clarification", "field": field, "query": query,
            "reason": "ambiguous_place" if candidates else "place_not_found",
            "message": f"{label}有多个同名地点，请确认具体名称或地址。" if candidates
                       else f"暂未找到可用于规划的{label}坐标，请补充完整地址或附近地标。",
            "candidates": [{key: item[key] for key in ("name", "address", "district")}
                           for item in candidates[:5]]}


def normalize_plans(data: dict, origin: dict, destination: dict, preference: str) -> dict:
    # 只保留分段完整且总耗时有效的方案，统一使用秒、米和明确的公交/地铁类型。
    raw = data.get("plans")
    if not isinstance(raw, list):
        raise ChatError("TRANSIT_UNAVAILABLE", "交通服务返回的规划数据不完整。")
    plans = []
    skipped = 0
    for plan in raw:
        if not isinstance(plan, dict) or not isinstance(plan.get("segments"), list):
            skipped += 1
            continue
        duration = number(plan.get("duration"), positive=True)
        if duration is None or not 1 <= len(plan["segments"]) <= 40:
            skipped += 1
            continue
        segments = []
        for segment in plan["segments"]:
            if not isinstance(segment, dict) or segment.get("type") not in ("walking", "bus"):
                break
            shaped = {"type": segment["type"], "duration_seconds": number(segment.get("duration"), positive=True),
                      "distance_meters": number(segment.get("distance"), positive=True)}
            if segment["type"] == "bus":
                name = text(segment.get("name"))
                departure, arrival = text(segment.get("departureStop")), text(segment.get("arrivalStop"))
                if not name or name == "?" or not departure or not arrival or "?" in (departure, arrival):
                    break
                shaped.update(type="metro" if segment.get("lineType") == 1 else "bus",
                              name=name, departure_stop=departure, arrival_stop=arrival,
                              via_stops=number(segment.get("viaStops")),
                              first_service=text(segment.get("startTime"), 20),
                              last_service=text(segment.get("endTime"), 20))
            segments.append(shaped)
        else:
            # for-else 仅在所有分段都通过校验时执行，任一分段无效则丢弃整条候选。
            rides = sum(segment["type"] in ("bus", "metro") for segment in segments)
            walking = number(plan.get("walkingDistance"))
            if walking == 0 and any(segment["type"] == "walking" for segment in segments):
                distances = [segment["distance_meters"] for segment in segments if segment["type"] == "walking"]
                walking = sum(distances) if all(distance is not None for distance in distances) else None
            plans.append({"duration_seconds": duration, "walking_distance_meters": walking,
                          "distance_meters": number(plan.get("distance"), positive=True),
                          "transfers": max(0, rides - 1), "tag": text(plan.get("tag")), "segments": segments})
            continue
        skipped += 1
    if raw and not plans:
        # 上游有数据但全部损坏属于服务异常，不能当作正常的“没有路线”。
        raise ChatError("TRANSIT_UNAVAILABLE", "交通服务未返回完整有效的路线，请稍后重试。")
    if preference == "fastest":
        # 只比较实际返回的候选，不承诺全局最快。
        plans.sort(key=lambda plan: plan["duration_seconds"])
    warnings = ["按查询时刻出发；耗时为上游估算，不含可靠的公交实时到站保证。"]
    if preference == "fastest":
        warnings.append("按推荐策略返回的候选耗时排序，不保证覆盖所有路线或全局最快。")
    if skipped:
        warnings.append("部分不完整的候选路线已忽略。")
    return {"status": "ok" if plans else "no_routes", "origin": origin, "destination": destination,
            "preference": preference, "departure": "now", "fetched_at": datetime.now(UTC).isoformat(),
            "plans": plans[:3], "warnings": warnings,
            "message": "" if plans else "没有查询到可用的公共交通路线，可尝试更明确的起终点。"}
