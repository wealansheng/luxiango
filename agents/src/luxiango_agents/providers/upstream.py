"""In-process Chelaile protocol adapter. Ported from the MIT licensed runtime.

See data/CHELAILE_LICENSE.txt. No local HTTP server is involved.
"""
import hashlib
import json
import math
import time
from datetime import datetime, timezone
from importlib.resources import files

from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
import base64
import httpx

from ..errors import ChatError

DEFAULTS = dict(s="h5", wxs="wx_app", sign="1", h5RealData="1", v="3.11.28", src="weixinapp_cx",
                ctm_mp="mp_wx", vc="2", favoriteGray="1", gpstype="wgs", geo_type="wgs", scene="1256")
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/132.0.0.0 Safari/537.36 MicroMessenger/7.0.20.1781(0x6700143B) NetType/WIFI MiniProgramEnv/Windows WindowsWechat/WMPF WindowsWechat(0x63090a13) UnifiedPCWindowsWechat(0xf254160a) XWEB/18055",
           "Referer": "https://servicewechat.com/wx71d589ea01ce3321/814/page-frame.html",
           "xweb_xhr": "1", "Content-Type": "text", "Accept": "*/*", "Accept-Encoding": "gzip, deflate"}
LIMIT = 16 * 1024 * 1024


def signature(params):
    value = "&".join(f'"{k}"="{v}"' for k, v in params.items()) + "qwihrnbtmj"
    return hashlib.md5(value.encode()).hexdigest()


def envelope(text):
    start = text.find("{")
    if start < 0:
        raise ValueError("missing envelope")
    raw, _ = json.JSONDecoder().raw_decode(text[start:])
    data = raw["jsonr"]["data"]
    if data.get("encryptResult"):
        ciphertext = base64.b64decode(data["encryptResult"], validate=True)
        decryptor = Cipher(algorithms.AES(b"FF32AE65FBFD19414EAAFF6291A54B42"), modes.ECB()).decryptor()
        padded = decryptor.update(ciphertext) + decryptor.finalize()
        unpadder = padding.PKCS7(128).unpadder()
        data = json.loads((unpadder.update(padded) + unpadder.finalize()).decode())
    if not isinstance(data, dict):
        raise ValueError("invalid data")
    return data


def search_result(raw):
    result, groups = raw.get("result") or {}, {}
    for item in result.get("lines", []):
        key = item.get("lineNo") or (item.get("name"), item.get("lineId"))
        line = groups.setdefault(key, {**item, "isSubway": item.get("subwayV2") == 1, "directions": []})
        line["directions"].append({k: item.get(k, "") for k in ("lineId", "direction", "startSn", "endSn")})
    for line in groups.values():
        line.update(next((d for d in line["directions"] if d["direction"] == 0), line["directions"][0]))
    return {"lines": list(groups.values()),
            "stations": [{**s, "gpsType": "gcj" if s.get("gpsType") == "gcj" else "wgs",
                          "isSubway": s.get("subwayV2") == 1} for s in result.get("stations", [])],
            "pois": [{**s, "name": s.get("sn1", ""), "address": s.get("sn1Address", ""),
                      "district": s.get("adname", ""), "gpsType": "gcj"} for s in result.get("pois", [])]}


def route_result(raw):
    route = raw.get("route") or {}
    plans = []
    for p in route.get("transits", []):
        segments = []
        for s in p.get("segments", []):
            w = s.get("walking") or {}
            if float(w.get("distance") or 0) > 0:
                segments.append({"type": "walking", "distance": float(w["distance"]), "duration": float(w.get("duration") or 0)})
            lines = (s.get("bus") or {}).get("buslines") or []
            if lines:
                b = lines[0]
                segment = {"type": "bus", "name": b.get("name", "?"), "lineType": b.get("lineType", 0),
                           "departureStop": (b.get("departure_stop") or {}).get("name", "?"),
                           "arrivalStop": (b.get("arrival_stop") or {}).get("name", "?"),
                           "duration": float(b.get("duration") or 0), "distance": float(b.get("distance") or 0),
                           "startTime": format_time(b.get("station_start_time")), "endTime": format_time(b.get("station_end_time"))}
                if b.get("via_num") not in (None, ""):
                    segment["viaStops"] = float(b["via_num"])
                segments.append(segment)
        plans.append({"duration": float(p.get("duration") or 0), "walkingDistance": float(p.get("walking_distance") or 0),
                      "distance": float(p.get("distance") or 0), "transitCount": p.get("cc", 0), "tag": p.get("tag", ""), "segments": segments})
    return {"plans": plans}


def format_time(value):
    return value[:2] + ":" + value[2:4] if isinstance(value, str) and len(value) >= 4 else ""


def bus_result(raw):
    result = []
    for b in raw.get("buses", [])[:8]:
        t = (b.get("travels") or [{}])[0]
        seconds = t.get("travelTime")
        eta = {k: t.get(k) for k in ("travelTime", "arrivalTime")} if type(seconds) in (int, float) and math.isfinite(seconds) and seconds >= 0 else None
        result.append({**{k: b.get(k) for k in ("busId", "order", "lat", "lng", "speed", "capacity", "distanceToWaitStn")},
                       "nextStop": b.get("nextStationName"), "eta": eta})
    return {"buses": result}


class ChelaileUpstream:
    def __init__(self, client: httpx.AsyncClient):
        self.client = client
        self.last_status, self.checked_at = "not_checked", None
        try:
            self.cities = json.loads(files("luxiango_agents").joinpath("data/cities.json").read_text(encoding="utf-8"))
            if not self.cities.get("cities") or any(not isinstance(c.get("cityId"), str) or not isinstance(c.get("cityName"), str) for c in self.cities["cities"]):
                raise ValueError("invalid cities")
        except (OSError, ValueError, KeyError, TypeError):
            self.cities = None

    def health(self):
        recent = self.checked_at and time.time() - self.checked_at < 900
        return {"status": (self.last_status if recent else "not_checked") if self.cities else "unavailable",
                "cities_ready": bool(self.cities),
                "checked_at": datetime.fromtimestamp(self.checked_at, timezone.utc).isoformat() if self.checked_at else None}

    async def request(self, endpoint, extra, *, raw_json=False):
        params = {**DEFAULTS, **extra}
        params["cryptoSign"] = signature(params)
        try:
            async with self.client.stream("GET", "https://web.chelaile.net.cn/api" + endpoint, params=params, headers=HEADERS) as response:
                response.raise_for_status()
                body = bytearray()
                async for chunk in response.aiter_bytes():
                    body.extend(chunk)
                    if len(body) > LIMIT or response.num_bytes_downloaded > LIMIT:
                        raise ValueError("upstream response budget")
                value = json.loads(body) if raw_json else envelope(body.decode())
                if not isinstance(value, dict):
                    raise ValueError("invalid upstream")
            self.last_status, self.checked_at = "ok", time.time()
            return value
        except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError, UnicodeError) as exc:
            self.last_status, self.checked_at = "unavailable", time.time()
            raise ChatError("TRANSIT_UNAVAILABLE", "交通服务暂时不可用，请稍后重试。") from exc

    async def query(self, path, params):
        # Internal dispatch preserves the Provider's normalized contract without an HTTP hop.
        try:
            if path == "/v1/cities":
                if not self.cities:
                    raise ValueError("cities unavailable")
                return {**self.cities, "origin": "file"}
            city = params.get("city_id", "")
            base = {"cityId": city, "localCityId": city}
            if path == "/v1/search":
                return search_result(await self.request("/bus/query!nSearch.action", {**base, "key": params["keyword"], "supportPhyStn": "true"}))
            if path == "/v1/transit/plan":
                return route_result(await self.request("/transfer/transit!integrate.action", {**base,
                    **{k: params[k] for k in ("origin_name", "origin_lat", "origin_lng", "dest_name", "dest_lat", "dest_lng")},
                    "gpstype": "gcj", "geo_type": "gcj", "strategy": params["strategy"], "isSelectTime": "0", "departure_time": str(int(time.time()*1000))}))
            if path == "/v1/reverse-geocode":
                lat, lng = params["lat"], params["lng"]
                data = await self.request("/transfer/transit!getLocationByGps.action", {"lat": lat, "lng": lng,
                    "geo_lat": lat, "geo_lng": lng, "gpsType": "wgs"}, raw_json=True)
                address = (data.get("regeocode") or {}).get("addressComponent") or {}
                return {"city": address.get("city") or address.get("province", "")}
            if path == "/v1/stops/nearby":
                lat, lng = params["lat"], params["lng"]
                data = await self.request("/bus/stop!encryptedHomePage.action", {**base, "localCityId": "undefined", "lat": lat, "lng": lng,
                    "geo_lat": lat, "geo_lng": lng, "type": "5", "permission": "0"})
                stops = []
                for s in data.get("nearSts", [])[:int(params.get("limit", 5))]:
                    lines = []
                    for li in s.get("lines", [])[:12]:
                        line = li.get("line") or {}
                        lines.append({**{k: line.get(k) for k in ("lineId", "name", "direction", "endSn", "firstTime", "lastTime")},
                                      "status": line.get("shortDesc") or line.get("nextOperationTimeDesc") or "",
                                      "preArrivalTime": li.get("preArrivalTime"),
                                      "targetOrder": (li.get("targetStation") or {}).get("order"),
                                      "targetStationId": (li.get("targetStation") or {}).get("sId"),
                                      "buses": [{k: b.get(k) for k in ("busId", "order", "travelTime", "arrivalTime", "distanceToDest", "capacity")} for b in li.get("stnStates", [])[:2]]})
                    distance = s.get("distance")
                    stops.append({"sId": s.get("sId"), "sn": s.get("sn"),
                                  **{k: s.get(k) for k in ("physicalStId", "namesakeStId", "firstLineId")},
                                  "distance": distance if isinstance(distance, (int, float)) and math.isfinite(distance) and distance >= 0 else None,
                                  "lines": lines, "isSubway": s.get("isSubway") == 1,
                                  "subwayLines": [{"name": (m.get("line") or {}).get("lineName", ""),
                                      "shortName": (m.get("line") or {}).get("shortName", ""),
                                      "directions": [{k: d.get(k) for k in ("destName", "firstTime", "lastTime")} for d in m.get("sublines", [])[:2]]}
                                      for m in s.get("subwayV2Lines", [])[:8]]})
                return {"stops": stops}
            if path == "/v1/lines/detail":
                data = await self.request("/bus/line!encryptedLineDetail.action", {**base, "lineId": params["line_id"], "lat": "", "lng": "", "geo_lat": "", "geo_lng": ""})
                return {"line": {k: (data.get("line") or {}).get(k) for k in ("lineId", "lineNo", "name", "direction", "startSn", "endSn", "firstTime", "lastTime", "price", "stationsNum")},
                        "stations": [{k: s.get(k) for k in ("order", "sId", "sn", "wgsLat", "wgsLng", "physicalStId", "namesakeStId")} for s in data.get("stations", [])[:240]],
                        "buses": [{k: b.get(k) for k in ("busId", "order", "lat", "lng", "speed", "capacity")} for b in data.get("buses", [])[:20]],
                        "reverseDirection": next(iter(data.get("otherlines") or []), None),
                        "depDesc": data.get("depDesc"), "preArrivalTime": data.get("preArrivalTime"), "targetOrder": data.get("targetOrder")}
            if path == "/v1/lines/buses":
                return bus_result(await self.request("/bus/line!busList.action", {**base, "lineId": params["line_id"],
                    "targetOrder": params["target_order"], "stationName": params["station_name"], "nextStationName": ""}))
            raise ValueError("unknown query")
        except (ValueError, TypeError, KeyError, AttributeError) as exc:
            raise ChatError("TRANSIT_UNAVAILABLE", "交通服务返回的数据不完整。") from exc
