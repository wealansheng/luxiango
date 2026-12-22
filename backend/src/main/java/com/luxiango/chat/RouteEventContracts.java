package com.luxiango.chat;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.ObjectMapper;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.Set;

/** 路线卡片只公开经核验的 GCJ-02 起终点与摘要，链接由前端固定模板生成。 */
public final class RouteEventContracts {
    /** Older gateways saved only the last card. Recover a connected itinerary from complete tool logs. */
    public static void restoreLegacyRoutes(Map<String, Object> artifacts, ObjectMapper json) {
        if (artifacts.containsKey("routes") || !(artifacts.get("route") instanceof Map<?, ?>)
                || !(artifacts.get("tool_logs") instanceof java.util.List<?> logs)) return;
        Map<String, Object> latest;
        try { latest = route(json.valueToTree(artifacts.get("route"))); }
        catch (RuntimeException invalid) { return; }

        var candidates = new LinkedHashMap<String, Object>();
        for (Object item : logs) {
            if (!(item instanceof Map<?, ?> log) || !("plan_transit_route".equals(log.get("name")) || "plan_map_route".equals(log.get("name")))
                    || !"ok".equals(log.get("status")) || !(log.get("result") instanceof String result)) continue;
            try {
                var value = json.readTree(result);
                if (!"ok".equals(value.path("status").asString()) || !value.path("plans").isArray()
                        || value.path("plans").isEmpty()) continue;
                var plan = value.path("plans").get(0);
                require(plan.path("segments").isArray());
                var lines = new ArrayList<String>();
                for (var segment : plan.path("segments")) {
                    String type = segment.path("type").asString();
                    require(Set.of("walking", "bus", "metro").contains(type));
                    if (!"walking".equals(type)) lines.add(segment.path("name").asString());
                }
                var card = new LinkedHashMap<String, Object>();
                card.put("origin", providerPoint(value.path("origin")));
                card.put("destination", providerPoint(value.path("destination")));
                card.put("preference", value.get("preference"));
                for (String field : java.util.List.of("duration_seconds", "walking_distance_meters", "transfers")) {
                    card.put(field, plan.get(field));
                }
                card.put("lines", lines);
                remember(candidates, route(json.valueToTree(card)));
            } catch (RuntimeException invalid) {
                // Truncated logs and incomplete provider results cannot supply map coordinates.
            }
        }
        if (!(candidates.get("routes") instanceof java.util.List<?> routes)) return;
        int latestIndex = -1;
        for (int i = 0; i < routes.size(); i++) {
            var candidate = (Map<?, ?>) routes.get(i);
            if (latest.get("origin").equals(candidate.get("origin"))
                    && latest.get("destination").equals(candidate.get("destination"))) latestIndex = i;
        }
        var recovered = new ArrayList<Map<String, Object>>();
        recovered.add(latest);
        Object origin = latest.get("origin");
        // Only retain earlier connected legs; unrelated searches must not become itinerary cards.
        for (int i = latestIndex - 1; i >= 0; i--) {
            @SuppressWarnings("unchecked") var candidate = (Map<String, Object>) routes.get(i);
            if (candidate.get("destination").equals(origin)) {
                recovered.addFirst(candidate);
                origin = candidate.get("origin");
            }
        }
        if (recovered.size() > 1) artifacts.put("routes", recovered);
    }

    private static Map<String, Object> providerPoint(JsonNode point) {
        require("gcj02".equals(point.path("coordinate_system").asString()));
        var output = new LinkedHashMap<String, Object>();
        output.put("name", point.get("name"));
        output.put("address", point.has("address") ? point.get("address") : "");
        output.put("latitude", point.get("lat"));
        output.put("longitude", point.get("lng"));
        return output;
    }

    /** Preserve every leg, replacing a repeated update for the same verified endpoints. */
    @SuppressWarnings("unchecked")
    public static void remember(Map<String,Object> artifacts, Map<String,?> route) {
        var routes = new ArrayList<Map<String,?>>();
        if (artifacts.get("routes") instanceof java.util.List<?> existing) {
            for (Object item : existing) if (item instanceof Map<?,?> value) routes.add((Map<String,?>)value);
        } else if (artifacts.get("route") instanceof Map<?,?> legacy) {
            routes.add((Map<String,?>)legacy);
        }
        int index = -1;
        for (int i=0;i<routes.size();i++) if (java.util.Objects.equals(routes.get(i).get("origin"), route.get("origin"))
                && java.util.Objects.equals(routes.get(i).get("destination"), route.get("destination"))) { index=i; break; }
        if (index >= 0) routes.set(index, route);
        else { require(routes.size() < 40); routes.add(route); }
        artifacts.put("routes",routes);
        artifacts.put("route",route); // Legacy consumers can still read the latest route.
    }
    public static Map<String, Object> route(JsonNode data) {
        require(data != null && data.isObject());
        var output = new LinkedHashMap<String, Object>();
        output.put("origin", point(data.get("origin")));
        output.put("destination", point(data.get("destination")));
        require(string(data.get("preference"), 30) && Set.of("recommended", "fewer_transfers", "less_walking", "fastest").contains(data.get("preference").asString()));
        output.put("preference", data.get("preference").asString());
        require(number(data.get("duration_seconds"), 0.001, 604800));
        output.put("duration_seconds", data.get("duration_seconds").asDouble());
        var walking = data.get("walking_distance_meters");
        require(walking != null && (walking.isNull() || number(walking, 0, 1000000)));
        output.put("walking_distance_meters", walking.isNull() ? null : walking.asDouble());
        var transfers = data.get("transfers");
        require(transfers != null && transfers.isIntegralNumber() && number(transfers, 0, 40));
        output.put("transfers", transfers.asInt());
        var lines = data.get("lines");
        require(lines != null && lines.isArray() && lines.size() <= 40);
        var names = new ArrayList<String>();
        for (var line : lines) { require(string(line, 160) && !line.asString().isBlank()); names.add(line.asString()); }
        output.put("lines", names);
        return output;
    }

    private static Map<String, Object> point(JsonNode point) {
        require(point != null && point.isObject() && string(point.get("name"), 160) && !point.get("name").asString().isBlank()
            && string(point.get("address"), 160) && number(point.get("latitude"), -90, 90) && number(point.get("longitude"), -180, 180));
        return Map.of("name", point.get("name").asString(), "address", point.get("address").asString(),
            "latitude", point.get("latitude").asDouble(), "longitude", point.get("longitude").asDouble());
    }
    private static boolean string(JsonNode value, int max) { return value != null && value.isString() && value.asString().length() <= max; }
    private static boolean number(JsonNode value, double min, double max) {
        return value != null && value.isNumber() && Double.isFinite(value.asDouble()) && value.asDouble() >= min && value.asDouble() <= max;
    }
    private static void require(boolean condition) { if (!condition) throw new IllegalArgumentException("Invalid route event"); }
    private RouteEventContracts() {}
}
