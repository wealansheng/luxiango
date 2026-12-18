"""Route intent hints and per-turn map request identity; no external search."""
import json
import re


def route_intent(text: str) -> bool:
    return bool(re.search(r"路线|怎么(?:去|走|坐车)|如何(?:去|到)|去往|前往|从.{1,80}到", text))


def route_key(args: dict) -> str:
    return json.dumps({key: str(args.get(key, default)).strip() for key, default in (
        ("city", ""), ("origin", ""), ("destination", ""), ("preference", "recommended"),
        ("origin_address", ""), ("destination_address", ""))}, sort_keys=True, ensure_ascii=False)


def route_leg_key(args: dict) -> str:
    # Re-querying one leg with another preference/address replaces that leg, not the itinerary.
    return json.dumps([str(args.get(key, "")).strip() for key in ("city", "origin", "destination")], ensure_ascii=False)
