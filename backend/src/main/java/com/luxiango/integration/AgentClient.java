package com.luxiango.integration;

import com.luxiango.common.ChatProperties;
import org.springframework.stereotype.Component;
import java.io.IOException;
import java.io.InputStream;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;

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
        var request = HttpRequest.newBuilder(URI.create(properties.agentBaseUrl().replaceAll("/+$", "")
                        + "/internal/v1/chat/stream"))
                .header("Content-Type", "application/json")
                .header("Accept", "text/event-stream")
                .header("Authorization", "Bearer " + properties.agentApiToken())
                .timeout(properties.headersTimeout())
                .POST(HttpRequest.BodyPublishers.ofByteArray(body)).build();
        return client.send(request, HttpResponse.BodyHandlers.ofInputStream());
    }
}
