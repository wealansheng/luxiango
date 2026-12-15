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
                    String card = """
                            {"title":"出行信息","submit_label":"提交","cancel_label":"取消","private":"secret","fields":[
                            {"key":"origin","type":"text","label":"起点","required":true,"default":"","max_length":100},
                            {"key":"preference","type":"single_select","label":"偏好","required":true,"default":"recommended","options":[{"value":"recommended","label":"推荐","private":"secret"}]},
                            {"key":"display_options","type":"multi_select","label":"展示","required":false,"default":[],"options":[{"value":"walking","label":"步行"}]}]}
                            """.replace("\n", "");
                    String events = request.contains("search-events") ? """
                            event: status
                            data: {"stage":"web_search","message":"正在联网查询","private":"secret"}

                            event: sources
                            data: {"sources":[{"id":"1","title":"地铁公告","url":"https://www.shmetro.com/notice","site_name":"www.shmetro.com","retrieved_at":"2026-12-15T10:00:00+08:00","summary":"private","private":"secret"}]}

                            event: answer_delta
                            data: {"content":"联网检索参考 [1]"}

                            event: done
                            data: {}

                            """
                            : request.contains("bad-source") ? "event: sources\ndata: {\"sources\":[{\"id\":\"1\",\"title\":\"x\",\"url\":\"javascript:alert(1)\",\"site_name\":\"x\",\"retrieved_at\":\"2026-12-15T10:00:00+08:00\"}]}\n\n"
                            : request.contains("date-card") ? "event: input_required\ndata: {\"question\":\"日期\",\"fields\":[\"travel_date\"],\"resume_token\":\"" + "a".repeat(43) + "\"}\n\nevent: done\ndata: {}\n\n"
                            : request.contains("human-card") ? "event: answer_delta\ndata: {\"content\":\"请补充起点\"}\n\n"
                            + "event: input_required\ndata: {\"question\":\"请补充起点\",\"fields\":[\"origin\"],\"resume_token\":\"" + "a".repeat(43) + "\",\"card\":" + card + "}\n\nevent: done\ndata: {}\n\n"
                            : request.contains("human-input") ? "event: answer_delta\ndata: {\"content\":\"请补充起点\"}\n\n"
                            + "event: input_required\ndata: {\"question\":\"请补充起点\",\"fields\":[\"origin\"],\"resume_token\":\"" + "a".repeat(43) + "\",\"thread_id\":\"private\"}\n\n"
                            + "event: done\ndata: {}\n\n"
                            : request.contains("malformed") ? "event: internal\ndata: {}\n\n"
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

    @Test void forwardsHumanInputWithoutExposingGraphThread() throws Exception {
        var response = post("{\"messages\":[],\"message\":\"human-input\"}");
        assertEquals(200, response.statusCode());
        assertTrue(response.body().contains("event: input_required"));
        assertTrue(response.body().contains("resume_token"));
        assertTrue(response.body().contains("event: done"));
        assertFalse(response.body().contains("thread_id"));
        assertFalse(response.body().contains("private"));
    }

    @Test void validatesResumeCapabilityFormat() throws Exception {
        int before = CALLS.get();
        assertEquals(400, post("{\"messages\":[],\"message\":\"hi\",\"resume_token\":\"bad\"}").statusCode());
        assertEquals(before, CALLS.get());
        assertEquals(200, post("{\"messages\":[],\"message\":\"hi\",\"resume_token\":\"" + "a".repeat(43) + "\"}").statusCode());
    }

    @Test void forwardsWhitelistedCardControlsAndStructuredSubmission() throws Exception {
        var response = post("{\"messages\":[],\"message\":\"human-card\"}");
        assertTrue(response.body().contains("single_select"));
        assertTrue(response.body().contains("multi_select"));
        assertFalse(response.body().contains("secret"));
        assertFalse(response.body().contains("private"));
        var submitted = post("{\"messages\":[],\"message\":\"submit\",\"resume_token\":\"" + "a".repeat(43)
                + "\",\"human_input\":{\"action\":\"submit\",\"values\":{\"origin\":\"人民广场\",\"display_options\":[\"walking\"]}}}");
        assertEquals(200, submitted.statusCode());
    }

    @Test void rejectsInvalidStructuredSubmissionsBeforeCallingAgent() throws Exception {
        int before = CALLS.get();
        assertEquals(400, post("{\"messages\":[],\"message\":\"submit\",\"human_input\":{\"action\":\"submit\",\"values\":{}}}").statusCode());
        assertEquals(400, post("{\"messages\":[],\"message\":\"submit\",\"resume_token\":\"" + "a".repeat(43)
                + "\",\"human_input\":{\"action\":\"unknown\",\"values\":{}}}").statusCode());
        assertEquals(before, CALLS.get());
    }

    @Test void forwardsPublicSearchEventsAndRejectsUnsafeSourceUrls() throws Exception {
        var response = post("{\"messages\":[],\"message\":\"search-events\"}");
        assertTrue(response.body().contains("event: status"));
        assertTrue(response.body().contains("event: sources"));
        assertTrue(response.body().contains("联网检索参考 [1]"));
        assertTrue(response.body().contains("event: done"));
        assertFalse(response.body().contains("summary"));
        assertFalse(response.body().contains("private"));
        assertFalse(response.body().contains("secret"));
        var bad = post("{\"messages\":[],\"message\":\"bad-source\"}");
        assertTrue(bad.body().contains("INVALID_STREAM"));
        assertFalse(bad.body().contains("javascript:"));
        assertFalse(bad.body().contains("event: done"));
    }

    @Test void forwardsDateConfirmationField() throws Exception {
        var response = post("{\"messages\":[],\"message\":\"date-card\"}");
        assertTrue(response.body().contains("travel_date"));
        assertFalse(response.body().contains("event: error"));
    }
}
