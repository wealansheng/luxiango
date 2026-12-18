package com.luxiango.service.impl;

import com.luxiango.common.ApiException;
import com.luxiango.common.TencentHealth;
import com.luxiango.common.UsageStorage;
import com.luxiango.config.ChatProperties;
import com.luxiango.config.PlatformProperties;
import com.luxiango.dto.FilterDTO;
import com.luxiango.mapper.OperationsMapper;
import com.luxiango.service.Access;
import com.luxiango.service.OperationsService;
import com.luxiango.service.Sessions;
import com.luxiango.vo.PageVO;
import org.springframework.core.env.Environment;
import org.springframework.stereotype.Service;

import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.sql.Timestamp;
import java.time.Duration;
import java.time.LocalDate;
import java.time.ZoneId;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.CompletableFuture;

/**
 * 运营监控服务：负责会话/请求/日志分页查询、用量汇总以及服务状态探测。
 *
 * <p>服务状态探测只读取 Agent 和交通服务的健康接口，不发起模型或地图付费调用；
 * 腾讯地图状态由 Agent 的最近实际调用结果归一化后展示。
 */
@Service
public class OperationsServiceImpl implements OperationsService {
    private final OperationsMapper mapper;
    private final Access access;
    private final Sessions sessions;
    private final ChatProperties chat;
    private final PlatformProperties config;
    private final HttpClient client = HttpClient.newBuilder()
            .connectTimeout(Duration.ofSeconds(2))
            .build();

    /** 后端与 Agent 的 Redis 配置指纹，用于发现两端用量快照存储配置不一致。 */
    private final String usageStoreFingerprint;

    public OperationsServiceImpl(OperationsMapper mapper, Access access, Sessions sessions,
                                 ChatProperties chat, PlatformProperties config, Environment environment) {
        this.mapper = mapper;
        this.access = access;
        this.sessions = sessions;
        this.chat = chat;
        this.config = config;
        this.usageStoreFingerprint = UsageStorage.fingerprint(
                environment.getProperty("spring.data.redis.host", "127.0.0.1"),
                environment.getProperty("spring.data.redis.port", Integer.class, 6379),
                environment.getProperty("spring.data.redis.database", Integer.class, 0),
                config.redisNamespace);
    }

    /** 限制筛选条件长度，避免超长条件进入 SQL 参数或审计日志。 */
    private String text(String value) {
        if (value == null) {
            return "";
        }
        if (value.length() > 200) {
            throw ApiException.bad("筛选条件过长。");
        }
        return value;
    }

    /** 默认查询最近 30 天，最多允许查询 366 天，时区固定为 Asia/Shanghai。 */
    private Timestamp[] range(FilterDTO f) {
        try {
            var today = LocalDate.now(ZoneId.of("Asia/Shanghai"));
            var from = f.from() == null || f.from().isBlank() ? today.minusDays(29) : LocalDate.parse(f.from());
            var to = f.to() == null || f.to().isBlank() ? today : LocalDate.parse(f.to());
            if (to.isBefore(from) || from.plusDays(366).isBefore(to)) {
                throw ApiException.bad("日期范围无效，最多查询 366 天。");
            }
            return new Timestamp[]{
                    Timestamp.from(from.atStartOfDay(ZoneId.of("Asia/Shanghai")).toInstant()),
                    Timestamp.from(to.plusDays(1).atStartOfDay(ZoneId.of("Asia/Shanghai")).toInstant())
            };
        } catch (java.time.format.DateTimeParseException ex) {
            throw ApiException.bad("日期格式须为 YYYY-MM-DD。");
        }
    }

    @Override
    public PageVO<Map<String, Object>> search(String resource, FilterDTO f) {
        access.require(switch (resource) {
            case "conversations" -> "chat:session:read";
            case "requests" -> "request:read";
            case "logs" -> "audit:read";
            default -> throw ApiException.missing();
        });
        var range = range(f);
        boolean contentAllowed = access.superAdmin(Access.current().id())
                || access.permissions(Access.current().id()).contains("chat:content:read");
        return mapper.search(
                resource,
                text(f.q()),
                text(f.user_id()),
                text(f.status()),
                text(f.model()),
                text(f.category()),
                range[0],
                range[1],
                f.page() == null ? 1 : f.page(),
                f.size() == null ? 20 : f.size(),
                contentAllowed);
    }

    @Override
    public Map<String, Object> statistics(FilterDTO f) {
        var range = range(f);
        return mapper.statistics(range[0], range[1], text(f.user_id()), text(f.model()), text(f.group_by()));
    }

    @Override
    public Map<String, Object> health() {
        Map<String, Object> result = new LinkedHashMap<>();
        result.put("backend", Map.of("status", "ok"));

        // MySQL、Redis 直接探测，但只返回 ok/unavailable，不暴露连接信息。
        try {
            mapper.ping();
            result.put("mysql", Map.of("status", "ok"));
        } catch (Exception ex) {
            result.put("mysql", Map.of("status", "unavailable"));
        }
        try {
            sessions.redis().opsForValue().get("lx:health:probe");
            result.put("redis", Map.of("status", "ok"));
        } catch (Exception ex) {
            result.put("redis", Map.of("status", "unavailable"));
        }

        // Agent 与交通服务并行探测；Agent 的健康响应中包含腾讯地图最近调用状态和用量回传状态。
        var agent = probe(chat.agentBaseUrl() + "/health/ready", "");
        var agentState = new LinkedHashMap<>(agent.join());
        var transit = agentState.remove("chelaile");
        result.put("tencent_map", agentState.remove("tencent_map"));
        if (result.get("tencent_map") == null) {
            // Agent 不可达时无法确认地图状态，明确显示为 unavailable，而不是假装没有配置。
            result.put("tencent_map", TencentHealth.sanitize(null, !"unavailable".equals(agentState.get("status"))));
        }
        result.put("agent", agentState);
        result.put("chelaile", transit == null ? Map.of("status", "unavailable") : transit);
        result.put("wechat", Map.of(
                "configured",
                !config.wechatAppId.isBlank() && !config.wechatAppSecret.isBlank()));
        return result;
    }

    /** 异步探测 HTTP 健康接口；只读取有限的 JSON 字段，不记录响应正文或密钥。 */
    private CompletableFuture<Map<String, Object>> probe(String url, String key) {
        var request = HttpRequest.newBuilder(URI.create(url))
                .timeout(Duration.ofSeconds(3))
                .GET();
        if (!key.isBlank()) {
            request.header("X-API-Key", key);
        }
        return client.sendAsync(request.build(), HttpResponse.BodyHandlers.ofString())
                .<Map<String, Object>>thenApply(response -> {
                    Map<String, Object> value = new LinkedHashMap<>();
                    value.put("status", response.statusCode() == 200 ? "ok" : "not_ready");
                    if (response.body().length() < 10000) {
                        try {
                            var body = mapper.object(response.body());
                            if (body.get("model_configured") instanceof Boolean flag) {
                                value.put("model_configured", flag);
                            }
                            if (url.equals(chat.agentBaseUrl() + "/health/ready")) {
                                if (body.get("chelaile") instanceof Map<?,?> traffic) {
                                    var status = traffic.get("status");
                                    value.put("chelaile", Map.of("status", status instanceof String && Set.of("ok","unavailable","not_checked").contains(status) ? status : "unavailable"));
                                }
                                value.put("tencent_map", TencentHealth.sanitize(body.get("tencent_map"), true));
                                value.put("usage_reporting", UsageStorage.status(
                                        body.get("usage_reporting"), usageStoreFingerprint));
                            }
                        } catch (RuntimeException ignored) {
                            // 非 JSON 或格式异常的健康响应忽略正文，仅保留 HTTP 状态。
                        }
                    }
                    return value;
                })
                .exceptionally(ex -> Map.of("status", "unavailable"));
    }
}
