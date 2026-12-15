package com.luxiango.common;

import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;
import java.util.Map;

@RestController
public class HealthController {
    private final ChatProperties properties;

    public HealthController(ChatProperties properties) { this.properties = properties; }

    @GetMapping("/health/live")
    public Map<String, String> live() { return Map.of("status", "ok"); }

    @GetMapping("/health/ready")
    public ResponseEntity<?> ready() {
        return properties.ready() ? ResponseEntity.ok(Map.of("status", "ok"))
                : ResponseEntity.status(503).body(Map.of("code", "NOT_READY", "message", "请配置 Agent 内部凭据。"));
    }
}
