package com.luxiango.chat;

import tools.jackson.databind.JsonNode;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.Set;

/** 校验人机确认表单，并按白名单重建允许暴露给前端的卡片字段。 */
public final class HumanInputContracts {
    /** 字段名由 Agent 自定义，只约束格式、保留键和数量，不限定业务含义。 */
    public static boolean fieldKey(String key) {
        return key != null && key.matches("[a-z][a-z0-9_]{0,39}") && !Set.of("constructor", "prototype").contains(key);
    }

    public static boolean validRequest(JsonNode data) {
        if (!string(data.get("question"), 600) || !string(data.get("resume_token"), 43)
                || !data.get("resume_token").asString().matches("[A-Za-z0-9_-]{43}")) return false;
        var fields = data.get("fields");
        if (fields == null || !fields.isArray() || fields.isEmpty() || fields.size() > 8) return false;
        var keys = new HashSet<String>();
        for (var key : fields) if (!key.isString() || !fieldKey(key.asString()) || !keys.add(key.asString())) return false;
        return true;
    }

    public static boolean validSubmission(JsonNode input) {
        // 网关只校验动作、类型和体积；必填项、条件项及候选值由 Agent 按保存的卡片校验。
        if (!input.isObject() || input.size() > 3 || !string(input.get("action"), 10)
                || !Set.of("submit", "cancel").contains(input.get("action").asString())) return false;
        for (String property : input.propertyNames()) if (!Set.of("action","values","custom_values").contains(property)) return false;
        var custom = input.get("custom_values");
        if (custom != null) {
            if (!custom.isObject() || custom.size() > 8) return false;
            for (String key : custom.propertyNames()) if (!fieldKey(key) || !string(custom.get(key),160)) return false;
        }
        var values = input.get("values");
        if (values == null) return input.size() == 1;
        if (!values.isObject() || values.size() > 8) return false;
        for (String key : values.propertyNames()) {
            if (!fieldKey(key)) return false;
            var value = values.get(key);
            if (value.isString()) { if (!string(value, 160)) return false; }
            else if (value.isArray() && value.size() <= 4) {
                for (var item : value) if (!string(item, 40)) return false;
            } else return false;
        }
        return true;
    }

    public static Map<String, Object> publicCard(JsonNode card) {
        // 不直接透传上游对象，避免候选内部元数据或未来新增字段进入公开接口。
        require(card != null && card.isObject() && string(card.get("title"), 80)
                && string(card.get("submit_label"), 40) && string(card.get("cancel_label"), 40));
        var fields = card.get("fields");
        require(fields != null && fields.isArray() && !fields.isEmpty() && fields.size() <= 8);
        var result = new ArrayList<Map<String, Object>>();
        var keys = new HashSet<String>();
        for (var field : fields) {
            require(field.isObject() && string(field.get("key"), 40) && string(field.get("label"), 160)
                    && string(field.get("type"), 20) && field.has("required") && field.get("required").isBoolean());
            String key = field.get("key").asString();
            String type = field.get("type").asString();
            // 禁止原型相关键名，并要求同一卡片内的字段键唯一。
            require(fieldKey(key) && keys.add(key));
            var shaped = new LinkedHashMap<String, Object>();
            shaped.put("key", key); shaped.put("type", type); shaped.put("label", field.get("label").asString());
            shaped.put("required", field.get("required").asBoolean());
            if (type.equals("text")) {
                require(field.has("max_length") && field.get("max_length").isIntegralNumber()
                        && field.get("max_length").asInt() > 0 && field.get("max_length").asInt() <= 160
                        && string(field.get("default"), 160));
                shaped.put("max_length", field.get("max_length").asInt());
                if (field.has("placeholder")) { require(string(field.get("placeholder"), 160)); shaped.put("placeholder", field.get("placeholder").asString()); }
            } else {
                require(Set.of("single_select", "multi_select").contains(type));
                var options = field.get("options");
                require(options != null && options.isArray() && !options.isEmpty() && options.size() <= 8);
                var cleanOptions = new ArrayList<Map<String, String>>();
                var optionKeys = new HashSet<String>();
                for (var option : options) {
                    require(option.isObject() && string(option.get("value"), 40) && string(option.get("label"), 160)
                            && optionKeys.add(option.get("value").asString()));
                    var clean = new LinkedHashMap<String, String>();
                    clean.put("value", option.get("value").asString()); clean.put("label", option.get("label").asString());
                    if (option.has("description")) { require(string(option.get("description"), 160)); clean.put("description", option.get("description").asString()); }
                    cleanOptions.add(clean);
                }
                shaped.put("options", cleanOptions);
                // 默认选择必须来自已声明选项，不能注入额外候选或任意组件。
                var defaults = field.get("default");
                if (type.equals("single_select")) require(string(defaults, 40)
                        && (defaults.asString().isEmpty() || optionKeys.contains(defaults.asString())));
                else {
                    require(defaults != null && defaults.isArray() && defaults.size() <= 4);
                    for (var value : defaults) require(string(value, 40) && optionKeys.contains(value.asString()));
                }
            }
            shaped.put("default", field.get("default"));
            if (field.has("visible_when")) {
                // 条件显示只传关联字段和值，实际分步显示由前端处理。
                var when = field.get("visible_when");
                require(when.isObject() && string(when.get("field"), 40) && string(when.get("value"), 40));
                shaped.put("visible_when", Map.of("field", when.get("field").asString(), "value", when.get("value").asString()));
            }
            result.add(shaped);
        }
        return Map.of("title", card.get("title").asString(), "submit_label", card.get("submit_label").asString(),
                "cancel_label", card.get("cancel_label").asString(), "fields", result);
    }

    private static boolean string(JsonNode value, int max) { return value != null && value.isString() && value.asString().length() <= max; }
    private static void require(boolean condition) { if (!condition) throw new IllegalArgumentException("Invalid human input card"); }
    private HumanInputContracts() {}
}
