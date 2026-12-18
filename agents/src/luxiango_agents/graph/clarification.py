"""Keep named route endpoints and ground clarification cards in query evidence.

These hints prevent redundant questions; they never supply coordinates or execute a route.
"""
import json
import re

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from ..providers.routing import normalized


def named_route(messages):
    overrides, cleared = {}, set()
    for message in reversed(messages):
        if not isinstance(message, HumanMessage) or not isinstance(message.content, str):
            continue
        text = message.content.strip()
        for pattern in (r"(?:^|[，。；\n])(?:请问|我想|请|帮我)?从?([^，。；！？?\n]{1,80}?)(?:怎么去|如何去|去往|前往)([^，。；！？?\n]{1,80})",
                        r"从([^，。；！？?\n]{1,80}?)到([^，。；！？?\n]{1,80})"):
            match = re.search(pattern, text)
            if match:
                result = {"origin": match[1].strip(), "destination": match[2].strip()}
                return {key: overrides.get(key, value) for key, value in result.items() if key not in cleared}
        # Later user edits and structured-card summaries take precedence over the old request.
        for key, labels in (("origin", "起点|出发地"), ("destination", "终点|目的地")):
            if key in overrides or key in cleared:
                continue
            if re.search(rf"(?:换|改|重选)[^，。；\n]{{0,8}}(?:{labels})|(?:{labels})[^，。；\n]{{0,8}}(?:换|改|重选)", text):
                cleared.add(key)
                continue
            for label, value in re.findall(rf"(?:^|[；\n])((?:{labels})[^：:；\n]{{0,12}})[：:]\s*(?:其他[：:])?([^；\n]{{1,160}})", text):
                if not re.search("地址|位置|所在|附近|区|路口", label):
                    overrides[key] = re.sub(r"（[^）]*）$", "", value).strip()
    return {}


def endpoint(field):
    key, label = field["key"], field["label"]
    if key in {"origin", "origin_name", "origin_address", "start", "start_place"} or re.search("起点|出发地", label):
        return "origin"
    if key in {"destination", "destination_name", "destination_address", "end", "end_place"} or re.search("终点|目的地", label):
        return "destination"
    return None


def latest_place_queries(messages, names):
    calls = {call["id"]: call for message in messages if isinstance(message, AIMessage)
             for call in message.tool_calls if call["name"] in {"plan_transit_route", "plan_map_route"}}
    result = {}
    for message in messages:
        if not isinstance(message, ToolMessage) or message.tool_call_id not in calls:
            continue
        call = calls[message.tool_call_id]
        try:
            data = json.loads(message.content)
        except (ValueError, TypeError):
            continue
        if not isinstance(data, dict):
            continue
        for key, name in names.items():
            if normalized(str(call["args"].get(key, ""))) == normalized(name):
                result[key] = data if data.get("field") == key else {"status": data.get("status")}
    return result


def prepare_card(card, messages):
    """Remove premature endpoint questions; use returned candidates for genuine ambiguity."""
    names = named_route(messages)
    if not names:
        return card, False
    evidence = latest_place_queries(messages, names)
    fields, removed = [], set()
    for field in card["fields"]:
        key = endpoint(field)
        if field.get("visible_when", {}).get("field") in removed:
            removed.add(field["key"])
            continue
        if not key or key not in names:
            fields.append(field)
            continue
        query = evidence.get(key)
        if not query or query.get("status") != "needs_clarification":
            removed.add(field["key"])
            continue
        candidates = query.get("candidates") or []
        if candidates:
            options = []
            for i, item in enumerate(candidates[:8]):
                if not isinstance(item, dict) or not isinstance(item.get("name"), str) or not item["name"].strip():
                    continue
                options.append({"value": f"candidate_{i}", "label": item["name"][:160],
                                "description": str(item.get("address") or item.get("district") or "")[:160]})
            if options:
                field = {"key": field["key"], "label": field["label"], "required": field.get("required", True),
                         "type": "single_select", "options": options, "default": ""}
        fields.append(field)
    if not removed and fields == card["fields"]:
        return card, False
    return {**card, "fields": fields, **({"title": "补充查询信息"} if removed else {})}, bool(removed)


def confirmed_inputs(pending, values, custom):
    fields = {field["key"]: field for field in pending["card"]["fields"]}
    result = []
    for key, field in fields.items():
        value = custom.get(key) or values.get(key)
        if value in (None, "", []):
            continue
        options = {item["value"]: item for item in field.get("options", [])}
        selected = value if isinstance(value, list) else [value]
        descriptions = [options[item].get("description", "") for item in selected if item in options]
        result.append({"key": key, "label": field["label"], "value": value,
                       "endpoint": endpoint(field), "address_hint": "、".join(filter(None, descriptions)) or (
                           value if isinstance(value, str) and re.search("地址|位置|区|路口|附近", field["label"]) else "")})
    return result


def apply_address_hints(args, inputs, names):
    result = dict(args)
    for item in inputs:
        key = item.get("endpoint")
        hint = item.get("address_hint")
        if (key and hint and key in names and normalized(result.get(key, "")) == normalized(names[key])
                and not result.get(key + "_address")):
            result[key + "_address"] = hint[:160]
    return result
