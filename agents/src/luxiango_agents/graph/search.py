"""能力提示、兜底检索参数与证据筛选；这些路由函数本身不访问外部服务。"""
import re
from datetime import datetime, timedelta, timezone

from ..providers.web import official


def capability_hint(text: str) -> str | None:
    # 仅识别明确的能力关键词；复杂语义和混合任务仍由模型工具参数与图校验协作处理。
    if re.search(r"跨城|高铁|动车|火车票|飞机|航班|长途|城际|列车", text):
        return "intercity"
    if re.search(r"停运|停驶|封站|关闭通知|运营调整", text):
        return "disruption"
    if re.search(r"票价|车费|门票|多少钱", text):
        return "fare"
    if re.search(r"时刻表|首班|末班|实时到站|还有几分钟|几点发车", text):
        return "schedule"
    if re.search(r"开放时间|营业时间|景点|景区", text):
        return "attraction"
    if re.search(r"攻略|游玩|旅游|一日游|两日游", text):
        return "guide"
    if re.search(r"周边|附近.*(吃|餐|酒店|玩|咖啡|美食)", text):
        return "nearby"
    if re.search(r"明天|后天|下周|下个月|\d{4}[-年/]\d{1,2}[-月/]\d{1,2}", text) and re.search(r"路线|怎么去|怎么走|公交|地铁|出发", text):
        return "future_route"
    return None


def resolve_date(value: str) -> str:
    # 相对日期按北京时间计算，其余用户原文保持不变，不擅自猜测具体日期。
    today = datetime.now(timezone(timedelta(hours=8))).date()
    if value in {"今天", "明天", "后天"}:
        return (today + timedelta(days={"今天": 0, "明天": 1, "后天": 2}[value])).isoformat()
    return value


def fallback_request(call: dict, args: dict, result: dict) -> dict:
    # 从已提取的查询参数构造搜索词，不把完整聊天记录提交给外部搜索服务。
    parts = [str(args.get(key, "")) for key in ("city", "origin", "origin_address", "destination", "destination_address", "keyword", "name")]
    city = args.get("city") or args.get("name") or result.get("city", "")
    if city and city not in parts:
        parts.insert(0, city)
    if not any(parts):
        # 已核验城市 ID 可作为检索上下文，但不能伪装为城市名称。
        parts = [str(args.get("city_id", ""))]
    return {"topic": "other", "query": " ".join(part for part in parts if part)[:240] + " 公共交通",
            "city": city, "origin": args.get("origin", ""),
            "destination": args.get("destination", ""), "travel_date": "",
            "reason": result.get("primary_reason") or result.get("primary_status") or result.get("status", "unavailable"),
            "message": result.get("message", "暂时未查到相关信息。")}


def evidence_selection(items: list[dict], request: dict, domains: list[str], limit: int) -> list[dict]:
    # 相关性沿用搜索 API 的结果顺序，优先官方域名；链接去重时保留首次出现的证据。
    unique = {}
    for item in items:
        unique.setdefault(item["url"], {**item, "official": official(item["url"], domains)})
    values = sorted(unique.values(), key=lambda item: (not item["official"],))
    if request["topic"] == "disruption":
        # 停运信息要求最近七天内有明确发布时间，检索时间不能代替发布时间。
        cutoff = datetime.now(timezone.utc) - timedelta(days=7)
        def recent(item):
            try:
                published = datetime.fromisoformat(item.get("published_at", "").replace("Z", "+00:00"))
                return published.replace(tzinfo=published.tzinfo or timezone(timedelta(hours=8))) >= cutoff
            except ValueError:
                return False
        values = [item for item in values if recent(item)]
    return [{**item, "id": str(index)} for index, item in enumerate(values[:limit], 1)]
