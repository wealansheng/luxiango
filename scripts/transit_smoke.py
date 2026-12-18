"""Optional real-upstream smoke test using public Shanghai landmarks, no device location."""
import asyncio
import httpx
from luxiango_agents.providers.chelaile import ChelaileProvider
from luxiango_agents.providers.upstream import ChelaileUpstream


async def main():
    async with httpx.AsyncClient(timeout=20) as client:
        provider = ChelaileProvider(ChelaileUpstream(client))
        cities = await provider.list_cities("上海")
        assert cities["cities"][0]["cityId"] == "034"
        search = await provider._get("/v1/search", {"city_id": "034", "keyword": "71"})
        assert search["lines"], "No line candidates"
        line = search["lines"][0]
        direction = line["directions"][0]["endSn"]
        detail = await provider.line_detail("上海", line["name"], direction)
        assert detail["status"] == "ok", detail["status"]
        station = detail["stations"][len(detail["stations"])//2]["sn"]
        buses = await provider.nearest_bus("上海", line["name"], station, direction)
        assert buses["status"] in {"ok", "no_buses"}, buses["status"]
        nearby = await provider.nearby_stops("上海", "人民广场")
        if nearby["status"] == "needs_clarification" and nearby.get("candidates"):
            candidate = nearby["candidates"][0]
            nearby = await provider.nearby_stops("上海", candidate["name"], candidate["address"])
        assert nearby["status"] in {"ok", "empty"}, nearby["status"]
        print({"cities": "ok", "search": "ok", "line_detail": detail["status"],
               "nearest_bus": buses["status"], "nearby_stops": nearby["status"]})


if __name__ == "__main__":
    asyncio.run(main())
