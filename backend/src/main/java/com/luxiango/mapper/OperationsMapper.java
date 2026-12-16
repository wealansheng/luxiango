package com.luxiango.mapper;

import com.luxiango.common.CallUsage;
import com.luxiango.vo.PageVO;
import org.springframework.stereotype.Repository;
import tools.jackson.databind.ObjectMapper;

import java.sql.Timestamp;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;

/**
 * 运营后台数据访问：会话/请求/日志列表、用量汇总和工具/腾讯地图调用明细。
 *
 * <p>所有动态值都通过问号参数传入；只有服务和白名单字段名可以拼接到 SQL 中。
 */
@Repository
public class OperationsMapper extends Db {
    /** 请求记录中允许按 JSON 明细聚合的字段，避免任何字符串都能拼进 SQL。 */
    private static final Set<String> BREAKDOWN_FIELDS = Set.of("tool_counts", "tencent_api_counts");

    public OperationsMapper(SqlMapper sql, ObjectMapper json) {
        super(sql, json);
    }

    /**
     * 按资源类型分页查询运营数据。
     *
     * @param content 是否有权读取会话正文；无权限时搜索只匹配会话标题
     */
    public PageVO<Map<String, Object>> search(String resource, String q, String user, String status,
                                             String model, String category, Timestamp from, Timestamp to,
                                             int page, int size, boolean content) {
        String table;
        String where;
        String columns = "*";
        var args = new ArrayList<Object>();

        switch (resource) {
            case "conversations" -> {
                table = "chat_conversation c";
                columns = "c.*,(SELECT r.status FROM chat_request r WHERE r.conversation_id=c.id ORDER BY r.created_at DESC LIMIT 1) AS status";
                where = "c.created_at>=? AND c.created_at<? AND (?='' OR c.user_id=?) AND (c.title LIKE ?"
                        + (content
                        ? " OR EXISTS(SELECT 1 FROM chat_turn t WHERE t.conversation_id=c.id AND (t.user_text LIKE ? OR t.assistant_text LIKE ?))"
                        : "")
                        + ") AND (?='' OR EXISTS(SELECT 1 FROM chat_request r WHERE r.conversation_id=c.id AND r.status=?))";
                args.addAll(Arrays.asList(from, to, user, user, "%" + q + "%"));
                if (content) {
                    args.addAll(List.of("%" + q + "%", "%" + q + "%"));
                }
                args.addAll(List.of(status, status));
            }
            case "requests" -> {
                table = "chat_request";
                where = "created_at>=? AND created_at<? AND (?='' OR user_id=?)"
                        + " AND (?='' OR status=? OR (?='error' AND status IN ('failed','timeout','interrupted')))"
                        + " AND (?='' OR model=?) AND (?='' OR id=? OR conversation_id=? OR error_code LIKE ?)";
                args.addAll(Arrays.asList(from, to, user, user, status, status, status,
                        model, model, q, q, q, "%" + q + "%"));
            }
            case "logs" -> {
                table = "audit_log";
                where = "created_at>=? AND created_at<? AND (?='' OR category=?)"
                        + " AND (actor_name LIKE ? OR action LIKE ? OR request_id=?)";
                args.addAll(Arrays.asList(from, to, category, category,
                        "%" + q + "%", "%" + q + "%", q));
            }
            default -> throw new IllegalArgumentException("Unknown operation resource");
        }

        long total = count("SELECT COUNT(*) FROM " + table + " WHERE " + where, args.toArray());
        size = Math.clamp(size, 1, 100);
        page = Math.clamp(page, 1, 100000);
        args.add(size);
        args.add((page - 1) * size);

        var rows = list("SELECT " + columns + " FROM " + table + " WHERE " + where
                + " ORDER BY created_at DESC,id LIMIT ? OFFSET ?", args.toArray());
        if (resource.equals("requests")) {
            // 请求表中的 JSON 字段先反序列化为 Map，前端调用明细可以直接读取。
            for (var row : rows) {
                for (String field : List.of("tool_counts", "tencent_api_counts")) {
                    if (row.get(field) instanceof String json) {
                        row.put(field, object(json));
                    }
                }
            }
        }
        return new PageVO<>(rows, total, page, size);
    }

    /**
     * 汇总所选日期范围的请求量、成功率、Token 和调用次数。
     * 同时返回概览 summary 与按日期/用户/模型分组的 items。
     */
    public Map<String, Object> statistics(Timestamp from, Timestamp to, String user, String model, String group) {
        String where = "created_at>=? AND created_at<? AND (?='' OR user_id=?) AND (?='' OR model=?)";
        Object[] args = {from, to, user, user, model, model};

        var summary = new LinkedHashMap<>(one(
                "SELECT COUNT(*) AS requests,COUNT(DISTINCT user_id) AS active_users,"
                        + "SUM(status IN ('complete','waiting_input')) AS successes,"
                        + "SUM(status NOT IN ('complete','waiting_input','streaming')) AS failures,"
                        + "SUM(total_token) AS total_token,SUM(model_calls) AS model_calls,"
                        + "SUM(tool_calls) AS tool_calls,SUM(tencent_api_calls) AS tencent_api_calls,"
                        + "COUNT(model_calls) AS calls_reported_requests,"
                        + "SUM(usage_status='reported') AS reported_requests,"
                        + "AVG(IF(finished_at IS NOT NULL,duration_ms,NULL)) AS avg_duration_ms,"
                        + "AVG(first_token_ms) AS avg_first_token_ms FROM chat_request WHERE " + where,
                args));

        summary.put("users", count("SELECT COUNT(*) FROM app_user WHERE merged_into IS NULL"));
        summary.put("new_users", count(
                "SELECT COUNT(*) FROM app_user WHERE merged_into IS NULL AND created_at>=? AND created_at<?",
                from, to));
        summary.put("conversations", count(
                "SELECT COUNT(*) FROM chat_conversation WHERE created_at>=? AND created_at<?",
                from, to));

        // 分组字段只允许这三种固定表达式；默认按上海时区的自然日分组。
        String bucket = switch (group) {
            case "user" -> "user_id";
            case "model" -> "COALESCE(model,'未报告')";
            default -> "DATE(CONVERT_TZ(created_at,'+00:00','+08:00'))";
        };
        var rows = list(
                "SELECT " + bucket + " AS bucket,COUNT(*) AS requests,"
                        + "SUM(status IN ('complete','waiting_input')) AS successes,"
                        + "SUM(total_token) AS total_token,SUM(model_calls) AS model_calls,"
                        + "SUM(tool_calls) AS tool_calls,SUM(tencent_api_calls) AS tencent_api_calls,"
                        + "COUNT(model_calls) AS calls_reported_requests,"
                        + "SUM(usage_status='reported') AS reported_requests FROM chat_request WHERE "
                        + where + " GROUP BY " + bucket + " ORDER BY bucket LIMIT 1000",
                args);

        // 把 tool_counts / tencent_api_counts 的 JSON 键展开成各工具、各端点的总次数。
        for (String field : List.of("tool_counts", "tencent_api_counts")) {
            var combined = breakdowns(field, "'all'", where, args);
            boolean reported = ((Number) summary.get("calls_reported_requests")).longValue() > 0;
            summary.put(field, reported ? combined.getOrDefault("all", Map.of()) : null);

            var grouped = breakdowns(field, bucket, where, args);
            for (var row : rows) {
                boolean rowReported = ((Number) row.get("calls_reported_requests")).longValue() > 0;
                row.put(field, rowReported
                        ? grouped.getOrDefault(String.valueOf(row.get("bucket")), Map.of())
                        : null);
            }
        }
        return Map.of("summary", summary, "items", rows);
    }

    /** 查询待回传用量的请求 ID；后端定时任务据此从 Redis 读取快照。 */
    public List<Map<String, Object>> pendingUsage() {
        return list("SELECT id FROM chat_request WHERE usage_status='pending' ORDER BY created_at LIMIT 500");
    }

    /**
     * 按 JSON 明细字段统计各名称次数。
     *
     * @param field 只允许 tool_counts 或 tencent_api_counts
     * @param bucket 分组表达式，例如 user_id、model 或按日期表达式
     */
    private Map<String, Map<String, Object>> breakdowns(String field, String bucket, String where, Object[] args) {
        if (!BREAKDOWN_FIELDS.contains(field)) {
            throw new IllegalArgumentException("Invalid breakdown field");
        }
        var result = new LinkedHashMap<String, Map<String, Object>>();
        var rows = list(
                "SELECT " + bucket + " AS bucket,jt.name,"
                        + "SUM(CAST(JSON_UNQUOTE(JSON_EXTRACT(r." + field + ",CONCAT('$.',jt.name))) AS UNSIGNED)) AS calls "
                        + "FROM chat_request r JOIN JSON_TABLE(JSON_KEYS(r." + field + "),'$[*]' COLUMNS(name VARCHAR(100) PATH '$')) jt "
                        + "WHERE " + where + " GROUP BY bucket,jt.name",
                args);
        for (var row : rows) {
            result.computeIfAbsent(String.valueOf(row.get("bucket")), key -> new LinkedHashMap<>())
                    .put((String) row.get("name"), row.get("calls"));
        }
        return result;
    }

    /** 幂等写入一次用量快照；只有 pending 状态才会更新，避免重复任务覆盖已入库数据。 */
    public void usage(String id, Long tokens, String model, boolean reported, boolean partial, CallUsage calls) {
        update("UPDATE chat_request SET usage_status='reported',total_token=?,model=?,token_reported=?,"
                        + "usage_partial=?,model_calls=?,tool_calls=?,tool_counts=?,"
                        + "tencent_api_calls=?,tencent_api_counts=? WHERE id=? AND usage_status='pending'",
                tokens,
                model,
                reported,
                partial,
                calls.modelCalls(),
                calls.toolCalls(),
                calls.toolCounts() == null ? null : json(calls.toolCounts()),
                calls.tencentCalls(),
                calls.tencentCounts() == null ? null : json(calls.tencentCounts()),
                id);
    }

    /** 超过 24 小时仍未收到快照的请求标记为未报告，避免一直停留在待回传。 */
    public void expireUsage() {
        update("UPDATE chat_request SET usage_status='unreported' WHERE usage_status='pending' "
                + "AND created_at<CURRENT_TIMESTAMP(3)-INTERVAL 24 HOUR LIMIT 1000");
    }

    /** 按保留策略分批清理过期数据；每次最多 1000 行，由调用方循环直到返回不足 1000。 */
    public int purge(String resource) {
        return switch (resource) {
            case "turns" -> update("DELETE FROM chat_turn WHERE created_at<CURRENT_TIMESTAMP(3)-INTERVAL 90 DAY LIMIT 1000");
            case "requests" -> update("DELETE FROM chat_request WHERE created_at<CURRENT_TIMESTAMP(3)-INTERVAL 90 DAY LIMIT 1000");
            case "logs" -> update("DELETE FROM audit_log WHERE created_at<CURRENT_TIMESTAMP(3)-INTERVAL 180 DAY LIMIT 1000");
            case "conversations" -> update("DELETE FROM chat_conversation WHERE created_at<CURRENT_TIMESTAMP(3)-INTERVAL 90 DAY "
                    + "AND NOT EXISTS(SELECT 1 FROM chat_turn t WHERE t.conversation_id=chat_conversation.id) LIMIT 1000");
            default -> 0;
        };
    }

    public void ping() {
        count("SELECT 1");
    }
}
