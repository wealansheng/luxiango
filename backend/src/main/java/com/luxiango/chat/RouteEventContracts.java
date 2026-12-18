package com.luxiango.chat;

import tools.jackson.databind.JsonNode;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.Set;

/** 路线卡片只公开经核验的 GCJ-02 起终点与摘要，链接由前端固定模板生成。 */
public final class RouteEventContracts {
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
