package com.luxiango.chat;

import tools.jackson.databind.JsonNode;
import java.net.URI;
import java.time.OffsetDateTime;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.Set;

/** 只公开搜索来源元数据；网页摘要、内部标记及上游诊断信息不经 SSE 下发。 */
public final class SearchEventContracts {
    public static Map<String, Object> status(JsonNode data) {
        // 阶段名限定在已支持集合，不能把任意内部图节点作为公开状态。
        require(string(data.get("stage"), 30) && Set.of("web_search", "answer").contains(data.get("stage").asString())
                && string(data.get("message"), 160));
        return Map.of("stage", data.get("stage").asString(), "message", data.get("message").asString());
    }

    public static Map<String, Object> sources(JsonNode data) {
        // 来源数量、编号和日期均受约束，以便正文引用与页面列表对应。
        var items = data.get("sources");
        require(items != null && items.isArray() && items.size() <= 5);
        var sources = new ArrayList<Map<String, String>>();
        var ids = new HashSet<String>();
        for (var item : items) {
            require(item.isObject() && string(item.get("id"), 1) && item.get("id").asString().matches("[1-5]")
                    && ids.add(item.get("id").asString()) && string(item.get("title"), 160)
                    && !item.get("title").asString().isBlank() && string(item.get("url"), 2048)
                    && safeUrl(item.get("url").asString()) && string(item.get("site_name"), 160)
                    && timestamp(item.get("retrieved_at")));
            var value = new LinkedHashMap<String, String>();
            for (String key : new String[]{"id", "title", "url", "site_name", "retrieved_at"}) value.put(key, item.get(key).asString());
            if (item.has("published_at")) { require(timestamp(item.get("published_at"))); value.put("published_at", item.get("published_at").asString()); }
            sources.add(value);
        }
        return Map.of("sources", sources);
    }

    private static boolean safeUrl(String value) {
        // 来源仅用于用户打开或复制；拒绝脚本协议、凭据、IP 和本地域名。
        try {
            URI uri = URI.create(value);
            String host = uri.getHost();
            return Set.of("https", "http").contains(uri.getScheme()) && host != null && host.contains(".")
                    && uri.getUserInfo() == null && !host.matches("[0-9.]+") && !host.endsWith(".local")
                    && !host.endsWith(".localhost") && !value.matches(".*[\\s\\p{Cntrl}].*");
        } catch (IllegalArgumentException invalid) { return false; }
    }

    private static boolean timestamp(JsonNode value) {
        // 要求携带时区，避免前端把发布时间与检索时间解释为不同本地时刻。
        if (!string(value, 40)) return false;
        try { OffsetDateTime.parse(value.asString()); return true; }
        catch (RuntimeException invalid) { return false; }
    }
    private static boolean string(JsonNode value, int max) { return value != null && value.isString() && value.asString().length() <= max; }
    private static void require(boolean condition) { if (!condition) throw new IllegalArgumentException("Invalid search event"); }
    private SearchEventContracts() {}
}
