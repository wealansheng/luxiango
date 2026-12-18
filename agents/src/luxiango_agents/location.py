"""Location belongs to a single request/checkpoint, never to model arguments."""
import math
import time
from contextvars import ContextVar
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Location(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    latitude: float = Field(ge=-90, le=90, allow_inf_nan=False)
    longitude: float = Field(ge=-180, le=180, allow_inf_nan=False)
    coordinate_system: Literal["wgs84"]
    accuracy_meters: float = Field(ge=0, le=100000, allow_inf_nan=False)
    captured_at: float = Field(description="Unix seconds", allow_inf_nan=False)

    @model_validator(mode="after")
    def fresh(self):
        if not -30 <= time.time() - self.captured_at <= 300:
            raise ValueError("location expired")
        return self


executing_location: ContextVar[dict | None] = ContextVar("executing_location", default=None)


def wgs_point(lat, lng, gps_type):
    """Invert the standard GCJ offset iteratively; never relabel GCJ as WGS."""
    lat, lng = float(lat), float(lng)
    if not math.isfinite(lat + lng) or not -90 <= lat <= 90 or not -180 <= lng <= 180:
        raise ValueError("invalid coordinate")
    if gps_type == "wgs":
        return lat, lng
    if gps_type != "gcj":
        raise ValueError("unknown coordinate system")
    if not (72.004 <= lng <= 137.8347 and 0.8293 <= lat <= 55.8271):
        return lat, lng
    def offset(a, b):
        x, y = b - 105, a - 35
        dlat = -100 + 2*x + 3*y + .2*y*y + .1*x*y + .2*math.sqrt(abs(x))
        dlat += (20*math.sin(6*x*math.pi)+20*math.sin(2*x*math.pi))*2/3
        dlat += (20*math.sin(y*math.pi)+40*math.sin(y/3*math.pi))*2/3
        dlat += (160*math.sin(y/12*math.pi)+320*math.sin(y*math.pi/30))*2/3
        dlng = 300+x+2*y+.1*x*x+.1*x*y+.1*math.sqrt(abs(x))
        dlng += (20*math.sin(6*x*math.pi)+20*math.sin(2*x*math.pi))*2/3
        dlng += (20*math.sin(x*math.pi)+40*math.sin(x/3*math.pi))*2/3
        dlng += (150*math.sin(x/12*math.pi)+300*math.sin(x/30*math.pi))*2/3
        rad = a*math.pi/180
        magic = 1-.006693421622965943*math.sin(rad)**2
        return (dlat*180/((6378245*(1-.006693421622965943))/(magic*math.sqrt(magic))*math.pi),
                dlng*180/(6378245/math.sqrt(magic)*math.cos(rad)*math.pi))
    a, b = lat, lng
    for _ in range(6):
        da, db = offset(a, b)
        a, b = lat-da, lng-db
    return a, b
