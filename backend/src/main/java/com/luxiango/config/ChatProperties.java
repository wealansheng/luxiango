package com.luxiango.config;

import org.springframework.boot.context.properties.ConfigurationProperties;
import java.time.Duration;

/** 绑定 luxiango 配置项：内部凭据、请求预算以及连接、整轮和空闲超时。 */
@ConfigurationProperties("luxiango")
public record ChatProperties(
        String agentBaseUrl, String agentApiToken, int maxBodyBytes,
        int maxHistoryMessages, int maxMessageChars, int maxContextChars,
        int maxConcurrentRequests, Duration connectTimeout, Duration headersTimeout,
        Duration requestTimeout, Duration idleTimeout, Duration heartbeatInterval) {
    public boolean ready() {
        // 这里只检查本地必需配置，不主动调用 Agent、模型或交通上游。
        return agentApiToken != null && !agentApiToken.isBlank();
    }
}
