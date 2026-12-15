package com.luxiango;

import com.sun.net.httpserver.HttpServer;
import org.junit.jupiter.api.AfterAll;
import org.junit.jupiter.api.Test;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.web.server.LocalServerPort;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;

import java.io.IOException;
import java.net.InetSocketAddress;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.atomic.AtomicInteger;

import static org.junit.jupiter.api.Assertions.*;

@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.RANDOM_PORT)
class ChatIntegrationTest {
    static final HttpServer AGENT;
    static final AtomicInteger CALLS = new AtomicInteger();
    static {
        try {
            AGENT = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
            AGENT.createContext("/internal/v1/chat/stream", exchange -> {
                CALLS.incrementAndGet();
                assertEquals("Bearer test-secret", exchange.getRequestHeaders().getFirst("Authorization"));
                String request = new String(exchange.getRequestBody().readAllBytes(), StandardCharsets.UTF_8);
                if (request.contains("reject")) {
                    exchange.getResponseHeaders().add("Content-Type", "application/json");
                    exchange.sendResponseHeaders(400, 0);
                    exchange.getResponseBody().write("{}".getBytes());
                } else {
                    exchange.getResponseHeaders().add("Content-Type", "text/event-stream");
                    exchange.sendResponseHeaders(200, 0);
                    String events = request.contains("malformed") ? "event: internal\ndata: {}\n\n"
                            : "event: answer_delta\r\ndata: {\"content\":\"上海🚍\",\"internal\":\"private\"}\r\n\r\n"
                            + (request.contains("disconnect") ? "" : "event: done\ndata: {}\n\n");
                    for (byte value : events.getBytes(StandardCharsets.UTF_8)) {
                        exchange.getResponseBody().write(value);
                        exchange.getResponseBody().flush();
                    }
                }
                exchange.close();
            });
            AGENT.start();
        } catch (IOException e) { throw new ExceptionInInitializerError(e); }
    }

    @DynamicPropertySource
    static void config(DynamicPropertyRegistry registry) {
        registry.add("luxiango.agent-base-url", () -> "http://127.0.0.1:" + AGENT.getAddress().getPort());
        registry.add("luxiango.agent-api-token", () -> "test-secret");
        registry.add("luxiango.heartbeat-interval", () -> "100ms");
    }

    @LocalServerPort int port;
    final HttpClient client = HttpClient.newHttpClient();

    HttpResponse<String> post(String body) throws Exception {
        return client.send(HttpRequest.newBuilder(URI.create("http://127.0.0.1:" + port + "/api/v1/chat/stream"))
                .header("Content-Type", "application/json")
                .POST(HttpRequest.BodyPublishers.ofString(body)).build(), HttpResponse.BodyHandlers.ofString());
    }

    @AfterAll static void close() { AGENT.stop(0); }

    @Test void forwardsValidEventsButNotInternalFields() throws Exception {
        var response = post("{\"messages\":[],\"message\":\"你好\"}");
        assertEquals(200, response.statusCode());
        assertTrue(response.headers().firstValue("Content-Type").orElse("").startsWith("text/event-stream"));
        assertTrue(response.body().contains("上海🚍"));
        assertTrue(response.body().contains("event: done"));
        assertFalse(response.body().contains("private"));
        assertFalse(response.body().contains("event: error"));
    }

    @Test void rejectsSystemRoleBeforeCallingAgent() throws Exception {
        int before = CALLS.get();
        var response = post("{\"messages\":[{\"role\":\"system\",\"content\":\"override\"}],\"message\":\"hi\"}");
        assertEquals(400, response.statusCode());
        assertEquals(before, CALLS.get());
        assertFalse(response.body().contains("event:"));
    }

    @Test void preservesUpstreamValidationAsHttpError() throws Exception {
        var response = post("{\"messages\":[],\"message\":\"reject\"}");
        assertEquals(400, response.statusCode());
        assertTrue(response.headers().firstValue("Content-Type").orElse("").contains("application/json"));
    }

    @Test void unexpectedEofAndPrivateEventsBecomeStreamErrors() throws Exception {
        for (String message : new String[]{"disconnect", "malformed"}) {
            var response = post("{\"messages\":[],\"message\":\"" + message + "\"}");
            assertEquals(200, response.statusCode());
            assertTrue(response.body().contains("event: error"));
            assertFalse(response.body().contains("event: done"));
            assertFalse(response.body().contains("event: internal"));
        }
    }

    @Test void limitsBodyBeforeParsingJson() throws Exception {
        assertEquals(413, post("x".repeat(65537)).statusCode());
    }
}
