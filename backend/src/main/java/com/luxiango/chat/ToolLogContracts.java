package com.luxiango.chat;

import tools.jackson.databind.JsonNode;
import java.time.OffsetDateTime;
import java.time.format.DateTimeParseException;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.Set;

/** 工具调用日志只保留展示所需字段，供管理后台会话记录按步骤查看。 */
public final class ToolLogContracts {
    private static final Set<String> STATUSES=Set.of("ok","error","invalid_arguments","skipped");
    public static Map<String,Object> toolLog(JsonNode data) {
        require(data != null && data.isObject() && data.size() <= 8);
        var name=data.get("name");var status=data.get("status");var args=data.get("args");
        var result=data.get("result");var error=data.get("error_code");var duration=data.get("duration_ms");
        require(name != null && name.isString() && name.asString().matches("[a-zA-Z][a-zA-Z0-9_]{0,79}"));
        require(status != null && status.isString() && STATUSES.contains(status.asString()));
        require(args != null && args.isString() && args.asString().length() <= 4000);
        require(result != null && result.isString() && result.asString().length() <= 4000);
        require(error != null && error.isString() && error.asString().matches("[A-Z0-9_]{0,64}"));
        require(duration != null && duration.isIntegralNumber() && duration.asLong() >= 0 && duration.asLong() <= 3600000);
        var output=new LinkedHashMap<String,Object>();
        output.put("name",name.asString());output.put("status",status.asString());
        output.put("args",args.asString());output.put("result",result.asString());
        output.put("error_code",error.asString());output.put("duration_ms",duration.asLong());
        var started=data.get("started_at");
        if(started != null && started.isString() && started.asString().length() <= 40) try {
            OffsetDateTime.parse(started.asString());output.put("started_at",started.asString());
        } catch(DateTimeParseException ignored) { }
        return output;
    }
    private static void require(boolean condition) { if(!condition) throw new IllegalArgumentException("Invalid tool log event"); }
    private ToolLogContracts() {}
}
