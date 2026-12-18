package com.luxiango;

import com.luxiango.common.ToolPolicy;
import com.luxiango.config.ChatProperties;
import com.luxiango.integration.AgentClient;
import com.luxiango.service.ToolPolicyService;
import com.sun.net.httpserver.HttpServer;
import org.junit.jupiter.api.Test;
import tools.jackson.databind.ObjectMapper;
import java.net.InetSocketAddress;
import java.time.Duration;
import java.util.Map;
import java.util.concurrent.atomic.AtomicReference;
import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;

class AgentPolicyClientTest {
    @Test void backendSnapshotReplacesUntrustedPolicyAndInternalCatalogRequiresCredential() throws Exception {
        var json = new ObjectMapper(); var body = new AtomicReference<String>(); var auth = new AtomicReference<String>();
        var server = HttpServer.create(new InetSocketAddress("127.0.0.1",0),0);
        server.createContext("/internal/v1/chat/stream",exchange -> {
            body.set(new String(exchange.getRequestBody().readAllBytes(),java.nio.charset.StandardCharsets.UTF_8));
            exchange.sendResponseHeaders(200,0); exchange.close();
        });
        server.createContext("/internal/v1/tools",exchange -> {
            auth.set(exchange.getRequestHeaders().getFirst("Authorization"));
            byte[] reply="{\"tools\":[],\"planning_prompt\":\"default\",\"key\":\"private\"}".getBytes(java.nio.charset.StandardCharsets.UTF_8);
            exchange.sendResponseHeaders(200,reply.length); exchange.getResponseBody().write(reply); exchange.close();
        });
        server.start();
        try {
            var properties = new ChatProperties("http://127.0.0.1:"+server.getAddress().getPort(),"internal",65536,40,8000,16000,8,
                    Duration.ofSeconds(2),Duration.ofSeconds(2),Duration.ofSeconds(5),Duration.ofSeconds(5),Duration.ofSeconds(1));
            var policies = mock(ToolPolicyService.class); when(policies.snapshot()).thenReturn(ToolPolicy.defaults());
            var client = new AgentClient(properties,policies,json);
            try (var response = client.open(json.writeValueAsBytes(Map.of("message","hello","tool_policy",Map.of("injected",true)))).body()) { response.readAllBytes(); }
            var sent = json.readTree(body.get()).get("tool_policy");
            assertFalse(sent.has("injected")); assertEquals(5,sent.get("tools").size());
            var catalog = client.toolCatalog(); assertEquals("Bearer internal",auth.get()); assertFalse(catalog.containsKey("key"));
            when(policies.snapshot()).thenReturn(Map.of());
            try (var response = client.open(json.writeValueAsBytes(Map.of("message","hello","tool_policy",Map.of("injected",true)))).body()) { response.readAllBytes(); }
            assertFalse(json.readTree(body.get()).has("tool_policy"));
        } finally { server.stop(0); }
    }
}
