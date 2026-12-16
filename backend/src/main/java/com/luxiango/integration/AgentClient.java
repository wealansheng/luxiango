package com.luxiango.integration;

import com.luxiango.config.ChatProperties;
import org.springframework.stereotype.Component;
import java.io.IOException;
import java.io.InputStream;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;

/** 通过服务端内部凭据连接 Agent，返回输入流供控制器逐帧转发。 */
@Component
public class AgentClient {
    private final HttpClient client;
    private final ChatProperties properties;

    public AgentClient(ChatProperties properties) {
        this.properties = properties;
        this.client = HttpClient.newBuilder().version(HttpClient.Version.HTTP_1_1)
                .connectTimeout(properties.connectTimeout()).build();
    }

    public HttpResponse<InputStream> open(byte[] body) throws IOException, InterruptedException {
        return open(body,java.util.UUID.randomUUID().toString());
    }

    public HttpResponse<InputStream> open(byte[] body,String requestId) throws IOException, InterruptedException {
        // 请求头等待与流接收分开控制；收到响应头后由控制器执行整轮和空闲超时检查。
        var request = HttpRequest.newBuilder(URI.create(properties.agentBaseUrl().replaceAll("/+$", "")
                        + "/internal/v1/chat/stream"))
                .header("Content-Type", "application/json")
                .header("Accept", "text/event-stream")
                .header("Authorization", "Bearer " + properties.agentApiToken())
                .header("X-Request-ID",requestId)
                .timeout(properties.headersTimeout())
                .POST(HttpRequest.BodyPublishers.ofByteArray(body)).build();
        // 不聚合完整响应体，保证模型增量和业务事件能及时抵达小程序。
        return client.send(request, HttpResponse.BodyHandlers.ofInputStream());
    }
}
