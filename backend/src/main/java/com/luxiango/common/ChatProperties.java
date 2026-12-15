package com.luxiango.common;

import org.springframework.boot.context.properties.ConfigurationProperties;
import java.time.Duration;

@ConfigurationProperties("luxiango")
public record ChatProperties(
        String agentBaseUrl, String agentApiToken, int maxBodyBytes,
        int maxHistoryMessages, int maxMessageChars, int maxContextChars,
        int maxConcurrentRequests, Duration connectTimeout, Duration headersTimeout,
        Duration requestTimeout, Duration idleTimeout, Duration heartbeatInterval) {
    public boolean ready() {
        return agentApiToken != null && !agentApiToken.isBlank();
    }
}
