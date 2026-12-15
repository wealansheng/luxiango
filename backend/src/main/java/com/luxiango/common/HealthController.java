package com.luxiango.common;

import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;
import java.util.Map;

/** 区分进程存活与配置就绪，探测过程不触发真实聊天或付费调用。 */
@RestController
public class HealthController {
    private final ChatProperties properties;

    public HealthController(ChatProperties properties) { this.properties = properties; }

    @GetMapping("/health/live")
    public Map<String, String> live() { return Map.of("status", "ok"); }

    @GetMapping("/health/ready")
    public ResponseEntity<?> ready() {
        // 配置就绪不代表所有上游均可用；连接故障由实际聊天请求处理。
        return properties.ready() ? ResponseEntity.ok(Map.of("status", "ok"))
                : ResponseEntity.status(503).body(Map.of("code", "NOT_READY", "message", "请配置 Agent 内部凭据。"));
    }
}
