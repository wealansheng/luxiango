"""从已查询路线构造公开地图卡片，只允许经核验的坐标与摘要，不暴露供应商信息。"""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError


class Point(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    name: str = Field(min_length=1, max_length=160)
    address: str = Field(max_length=160)
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)


class RouteData(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    origin: Point
    destination: Point
    preference: Literal["recommended", "fewer_transfers", "less_walking", "fastest"]
    duration_seconds: float = Field(gt=0, le=604800)
    walking_distance_meters: float | None = Field(ge=0, le=1000000)
    transfers: int = Field(ge=0, le=40)
    lines: list[str] = Field(max_length=40)


def public_route(value):
    if value.get("status") != "ok" or not value.get("plans"):
        return None
    try:
        def point(item):
            if item.get("coordinate_system") != "gcj02":
                raise ValueError("Unverified coordinates")
            return {"name": item["name"], "address": item.get("address", ""), "latitude": item["lat"], "longitude": item["lng"]}
        plan = value["plans"][0]
        data = RouteData(origin=point(value["origin"]), destination=point(value["destination"]),
            preference=value["preference"], duration_seconds=plan["duration_seconds"],
            walking_distance_meters=plan["walking_distance_meters"], transfers=plan["transfers"],
            lines=[part["name"] for part in plan["segments"] if part["type"] in {"bus", "metro"}])
        if any(not name.strip() or len(name) > 160 for name in data.lines):
            return None
        return data.model_dump()
    except (KeyError, TypeError, ValueError, ValidationError):
        # 文本回复仍可说明已有结果；不能为不完整路线构造虚假地图位置。
        return None
