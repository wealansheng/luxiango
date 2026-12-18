package com.luxiango.common;

import java.util.*;

/** Validated internal configuration. Tool IDs and required interaction support are server controlled. */
public final class ToolPolicy {
    public static final List<String> NAMES = List.of("plan_transit_route", "plan_map_route", "list_cities", "search_transit", "request_human_input");
    public static final List<String> LABELS = List.of("交通路线规划", "腾讯地图路线规划", "城市查询", "线路与站点查询", "用户信息确认");
    private ToolPolicy() {}
    public static boolean integer(Object value) { return value instanceof Integer || value instanceof Long || value instanceof Short || value instanceof Byte; }

    public static Map<String,Object> defaults() {
        var tools = new ArrayList<Map<String,Object>>();
        for (int i = 0; i < NAMES.size(); i++) tools.add(new LinkedHashMap<>(Map.of(
                "name", NAMES.get(i), "enabled", true, "priority", (i + 1) * 10, "prompt", "")));
        return new LinkedHashMap<>(Map.of("tools", tools, "planning_prompt", "", "map_fallback_enabled", true));
    }

    public static Map<String,Object> validate(Map<String,Object> config) {
        if (config == null || !config.keySet().equals(Set.of("tools", "planning_prompt", "map_fallback_enabled")))
            throw ApiException.bad("工具配置字段无效。");
        if (!(config.get("planning_prompt") instanceof String prompt) || prompt.length() > 8000
                || !(config.get("map_fallback_enabled") instanceof Boolean)) throw ApiException.bad("规划提示词或兜底设置无效。");
        if (!(config.get("tools") instanceof List<?> tools) || tools.size() != NAMES.size())
            throw ApiException.bad("必须包含全部工具配置。");
        var seen = new HashSet<String>();
        var priorities = new HashSet<Integer>();
        for (Object item : tools) {
            if (!(item instanceof Map<?,?> tool) || !tool.keySet().equals(Set.of("name", "enabled", "priority", "prompt"))
                    || !(tool.get("name") instanceof String name) || !NAMES.contains(name) || !seen.add(name)
                    || !(tool.get("enabled") instanceof Boolean enabled)
                    || !(tool.get("priority") instanceof Number priority) || !integer(priority) || priority.longValue() != priority.intValue()
                    || priority.intValue() < 1 || priority.intValue() > 999 || !priorities.add(priority.intValue())
                    || !(tool.get("prompt") instanceof String instruction) || instruction.length() > 4000)
                throw ApiException.bad("工具名称、启用状态、提示词或优先级无效；优先级须为 1–999 的不同整数。");
            if (name.equals("request_human_input") && !enabled) throw ApiException.bad("用户信息确认是必要工具，不能禁用。");
        }
        var byName = new HashMap<String,Boolean>();
        for (Object item : tools) { var tool = (Map<?,?>)item; byName.put((String)tool.get("name"), (Boolean)tool.get("enabled")); }
        if (byName.get("search_transit") && !byName.get("list_cities"))
            throw ApiException.bad("线路与站点查询依赖城市查询，请同时启用或先禁用线路查询。");
        return config;
    }

    public static List<Map<String,Object>> catalog() {
        var result = new ArrayList<Map<String,Object>>();
        for (int i = 0; i < NAMES.size(); i++) result.add(Map.of("name", NAMES.get(i), "label", LABELS.get(i),
                "required", NAMES.get(i).equals("request_human_input")));
        return result;
    }
}
