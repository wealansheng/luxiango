package com.luxiango.chat;

import tools.jackson.databind.JsonNode;
import java.time.OffsetDateTime;
import java.time.format.DateTimeParseException;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.Set;

/**
 * 工具调用日志契约：Agent 通过内部 tool_log 事件上报一次工具执行结果，
 * 后端只保留管理后台展示所需字段，并限制长度和枚举值，避免原始载荷直接进入数据库。
 */
public final class ToolLogContracts {
    /** 前端支持展示的工具调用状态，未知状态一律拒绝。 */
    private static final Set<String> STATUSES = Set.of("ok", "error", "invalid_arguments", "skipped");

    /** 单次工具日志中参数与结果的最大字符数，按 Unicode 码点计数，与 Agent 侧保持一致。 */
    private static final int MAX_TEXT_CODE_POINTS = 4000;

    /** 单次工具耗时上限（毫秒），超过上限视为异常数据。 */
    private static final long MAX_DURATION_MS = 3_600_000L;

    /**
     * 校验并重建工具日志。
     *
     * @param data Agent 上报的 tool_log 事件数据
     * @return 只包含白名单字段的日志 Map，可直接写入会话 artifacts
     */
    public static Map<String, Object> toolLog(JsonNode data) {
        require(data != null && data.isObject() && data.size() <= 8);

        JsonNode name = data.get("name");
        JsonNode status = data.get("status");
        JsonNode args = data.get("args");
        JsonNode result = data.get("result");
        JsonNode errorCode = data.get("error_code");
        JsonNode duration = data.get("duration_ms");

        // 工具名限制为安全标识符，防止前端或日志中出现任意脚本/超长文本。
        require(name != null && name.isString()
                && name.asString().matches("[a-zA-Z][a-zA-Z0-9_]{0,79}"));
        require(status != null && status.isString() && STATUSES.contains(status.asString()));
        require(args != null && args.isString() && codePointLength(args.asString()) <= MAX_TEXT_CODE_POINTS);
        require(result != null && result.isString() && codePointLength(result.asString()) <= MAX_TEXT_CODE_POINTS);
        require(errorCode != null && errorCode.isString()
                && errorCode.asString().matches("[A-Z0-9_]{0,64}"));
        require(duration != null && duration.isIntegralNumber()
                && duration.asLong() >= 0 && duration.asLong() <= MAX_DURATION_MS);

        Map<String, Object> output = new LinkedHashMap<>();
        output.put("name", name.asString());
        output.put("status", status.asString());
        output.put("args", args.asString());
        output.put("result", result.asString());
        output.put("error_code", errorCode.asString());
        output.put("duration_ms", duration.asLong());

        // started_at 为可选字段；只有合法的 UTC/时区偏移时间才保留，避免前端解析失败。
        JsonNode started = data.get("started_at");
        if (started != null && started.isString() && started.asString().length() <= 40) {
            try {
                OffsetDateTime.parse(started.asString());
                output.put("started_at", started.asString());
            } catch (DateTimeParseException ignored) {
                // 非法时间不阻断整条会话，直接省略该字段。
            }
        }
        return output;
    }

    private static int codePointLength(String value) {
        return value.codePointCount(0, value.length());
    }

    private static void require(boolean condition) {
        if (!condition) {
            throw new IllegalArgumentException("Invalid tool log event");
        }
    }

    private ToolLogContracts() {
    }
}
