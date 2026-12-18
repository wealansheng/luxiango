package com.luxiango.integration;

import com.luxiango.config.ChatProperties;
import com.luxiango.service.ToolPolicyService;
import tools.jackson.databind.ObjectMapper;
import tools.jackson.core.type.TypeReference;
import org.springframework.stereotype.Component;
import java.io.IOException;
import java.io.InputStream;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.util.Map;
import java.util.LinkedHashMap;

/** 通过服务端内部凭据连接 Agent，返回输入流供控制器逐帧转发。 */
@Component
public class AgentClient {
    private final HttpClient client;
    private final ChatProperties properties;
    private final ToolPolicyService policies;
    private final ObjectMapper json;

    public AgentClient(ChatProperties properties, ToolPolicyService policies, ObjectMapper json) {
        this.properties = properties;
        this.policies = policies;
        this.json = json;
        this.client = HttpClient.newBuilder().version(HttpClient.Version.HTTP_1_1)
                .connectTimeout(properties.connectTimeout()).build();
    }

    public HttpResponse<InputStream> open(byte[] body) throws IOException, InterruptedException {
        return open(body,java.util.UUID.randomUUID().toString());
    }

    public HttpResponse<InputStream> open(byte[] body,String requestId) throws IOException, InterruptedException {
        // Only backend storage supplies policy; public chat input cannot override it.
        Map<String,Object> payload = json.readValue(body, new TypeReference<Map<String,Object>>() {});
        var policy = policies.snapshot();
        if (policy.isEmpty()) payload.remove("tool_policy"); else payload.put("tool_policy", policy);
        // 请求头等待与流接收分开控制；收到响应头后由控制器执行整轮和空闲超时检查。
        var request = HttpRequest.newBuilder(URI.create(properties.agentBaseUrl().replaceAll("/+$", "")
                        + "/internal/v1/chat/stream"))
                .header("Content-Type", "application/json")
                .header("Accept", "text/event-stream")
                .header("Authorization", "Bearer " + properties.agentApiToken())
                .header("X-Request-ID",requestId)
                .timeout(properties.headersTimeout())
                .POST(HttpRequest.BodyPublishers.ofByteArray(json.writeValueAsBytes(payload))).build();
        // 不聚合完整响应体，保证模型增量和业务事件能及时抵达小程序。
        return client.send(request, HttpResponse.BodyHandlers.ofInputStream());
    }

    public Map<String,Object> toolCatalog() {
        try {
            var request = HttpRequest.newBuilder(URI.create(properties.agentBaseUrl().replaceAll("/+$", "") + "/internal/v1/tools"))
                    .header("Authorization", "Bearer " + properties.agentApiToken())
                    .timeout(java.time.Duration.ofSeconds(3)).GET().build();
            var response = client.send(request, HttpResponse.BodyHandlers.ofString());
            if (response.statusCode() != 200 || response.body().length() > 60000) return Map.of("status", "unavailable");
            var result = new LinkedHashMap<String,Object>(json.readValue(response.body(), new TypeReference<Map<String,Object>>() {}));
            result.keySet().retainAll(java.util.Set.of("tools", "planning_prompt"));
            result.put("status", "ok");
            return result;
        } catch (InterruptedException ex) {
            Thread.currentThread().interrupt();
            return Map.of("status", "unavailable");
        } catch (Exception ex) {
            return Map.of("status", "unavailable");
        }
    }
}
