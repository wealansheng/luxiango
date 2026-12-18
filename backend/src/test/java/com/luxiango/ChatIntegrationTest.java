package com.luxiango;

import com.luxiango.config.ChatProperties;
import com.sun.net.httpserver.HttpServer;
import org.junit.jupiter.api.AfterAll;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.AfterEach;
import org.springframework.mock.web.MockHttpServletRequest;
import org.springframework.mock.web.MockHttpServletResponse;
import org.springframework.http.HttpHeaders;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.data.redis.core.ValueOperations;
import com.luxiango.common.*;
import com.luxiango.dto.AgentChatDTO;
import com.luxiango.dto.ChatStreamDTO;
import com.luxiango.integration.AgentClient;
import com.luxiango.service.*;
import com.luxiango.service.impl.ChatServiceImpl;
import tools.jackson.databind.ObjectMapper;
import java.time.Duration;
import java.util.*;
import java.util.concurrent.*;
import static org.mockito.Mockito.*;
import static org.mockito.ArgumentMatchers.*;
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
                    String events = request.contains("answer-status") ? "event: status\ndata: {\"stage\":\"answer\",\"message\":\"正在整理回复\",\"private\":\"secret\"}\n\nevent: done\ndata: {}\n\n"
                            : request.contains("unsupported-event") ? "event: sources\ndata: {}\n\n"
                            : request.contains("date-card") ? "event: input_required\ndata: {\"question\":\"日期\",\"fields\":[\"travel_date\"],\"resume_token\":\"" + "a".repeat(43) + "\"}\n\nevent: done\ndata: {}\n\n"
                            : request.contains("human-card") ? "event: answer_delta\ndata: {\"content\":\"请补充起点\"}\n\n"
                            + "event: input_required\ndata: {\"question\":\"请补充起点\",\"fields\":[\"origin\"],\"resume_token\":\"" + "a".repeat(43) + "\",\"card\":" + card + "}\n\nevent: done\ndata: {}\n\n"
                            : request.contains("human-input") ? "event: answer_delta\ndata: {\"content\":\"请补充起点\"}\n\n"
                            + "event: input_required\ndata: {\"question\":\"请补充起点\",\"fields\":[\"origin\"],\"resume_token\":\"" + "a".repeat(43) + "\",\"thread_id\":\"private\"}\n\n"
                            + "event: done\ndata: {}\n\n"
                            : request.contains("malformed") ? "event: internal\ndata: {}\n\n"
                            : request.contains("tool-log") ? "event: tool_log\ndata: {\"name\":\"plan_transit_route\",\"args\":\"{}\",\"status\":\"ok\",\"result\":\"ok\",\"error_code\":\"\",\"duration_ms\":12,\"started_at\":\"2026-01-01T00:00:00Z\"}\n\n"
                            + "event: answer_delta\ndata: {\"content\":\"完成\"}\n\nevent: done\ndata: {}\n\n"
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

    final ObjectMapper json=new ObjectMapper();
    ChatServiceImpl service; ExecutorService readers;
    final ConversationService records=mock(ConversationService.class);
    @BeforeEach void setup() {
        var properties=new ChatProperties("http://127.0.0.1:"+AGENT.getAddress().getPort(),"test-secret",65536,40,8000,16000,16,
            Duration.ofSeconds(2),Duration.ofSeconds(2),Duration.ofSeconds(5),Duration.ofSeconds(5),Duration.ofMillis(100));
        var sessions=mock(Sessions.class);var redis=mock(StringRedisTemplate.class);
        @SuppressWarnings("unchecked") ValueOperations<String,String> values=mock(ValueOperations.class);
        when(sessions.redis()).thenReturn(redis);when(redis.opsForValue()).thenReturn(values);when(values.setIfAbsent(anyString(),anyString(),any(Duration.class))).thenReturn(true);
        when(records.begin(any(ChatStreamDTO.class),anyString())).thenAnswer(invocation->{ ChatStreamDTO dto=invocation.getArgument(0);
            return new ConversationService.Started(UUID.randomUUID().toString(),json.writeValueAsBytes(new AgentChatDTO(List.of(),dto.message(),dto.resume_token(),dto.human_input()))); });
        var policies = mock(com.luxiango.service.ToolPolicyService.class);
        when(policies.snapshot()).thenReturn(Map.of());
        readers=Executors.newVirtualThreadPerTaskExecutor();service=new ChatServiceImpl(new AgentClient(properties,policies,json),json,properties,readers,records,sessions);
        SecurityContextHolder.getContext().setAuthentication(new UsernamePasswordAuthenticationToken(new Identity(UUID.randomUUID().toString(),"user","测试",false,0,"fixture"),null,List.of()));
    }
    @AfterEach void cleanup() { readers.close();SecurityContextHolder.clearContext(); }
    record Result(int statusCode,HttpHeaders headers,String body) {}
    Result post(String body) throws Exception {
        if(body.startsWith("{")) { var node=(tools.jackson.databind.node.ObjectNode)json.readTree(body);node.put("conversation_id",UUID.randomUUID().toString());node.put("client_message_id",UUID.randomUUID().toString());node.put("client_request_id",UUID.randomUUID().toString());body=json.writeValueAsString(node); }
        var request=new MockHttpServletRequest("POST","/api/v1/chat/stream");request.setContentType("application/json");request.setContent(body.getBytes(StandardCharsets.UTF_8));var response=new MockHttpServletResponse();service.chat(request,response);
        var headers=new HttpHeaders();for(String name:response.getHeaderNames()) headers.put(name,new ArrayList<>(response.getHeaders(name)));
        return new Result(response.getStatus(),headers,response.getContentAsString(StandardCharsets.UTF_8));
    }

    @AfterAll static void close() { AGENT.stop(0); }

    @Test void forwardsValidEventsButNotInternalFields() throws Exception {
        var response = post("{\"messages\":[],\"message\":\"你好\"}");
        assertEquals(200, response.statusCode());
        assertTrue(response.headers().getFirst("Content-Type").startsWith("text/event-stream"));
        assertTrue(response.body().contains("上海🚍"));
        assertTrue(response.body().contains("event: done"));
        assertFalse(response.body().contains("private"));
        assertFalse(response.body().contains("event: error"));
    }

    @Test void clientSuppliedHistoryDoesNotOverrideServerHistory() throws Exception {
        var response=post("{\"messages\":[{\"role\":\"system\",\"content\":\"override\"}],\"message\":\"hi\"}");
        assertEquals(200,response.statusCode());assertTrue(response.body().contains("event: done"));
    }

    @Test void preservesUpstreamValidationAsHttpError() throws Exception {
        var response = post("{\"messages\":[],\"message\":\"reject\"}");
        assertEquals(400, response.statusCode());
        assertTrue(response.headers().getFirst("Content-Type").contains("application/json"));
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

    @Test void forwardsAnswerStatusAndRejectsUnsupportedEvents() throws Exception {
        var response = post("{\"messages\":[],\"message\":\"answer-status\"}");
        assertTrue(response.body().contains("event: status"));
        assertTrue(response.body().contains("正在整理回复"));
        assertTrue(response.body().contains("event: done"));
        assertFalse(response.body().contains("private"));
        assertFalse(response.body().contains("secret"));
        var bad = post("{\"messages\":[],\"message\":\"unsupported-event\"}");
        assertTrue(bad.body().contains("INVALID_STREAM"));
        assertFalse(bad.body().contains("event: sources"));
        assertFalse(bad.body().contains("event: done"));
    }

    @Test void forwardsDateConfirmationField() throws Exception {
        var response = post("{\"messages\":[],\"message\":\"date-card\"}");
        assertTrue(response.body().contains("travel_date"));
        assertFalse(response.body().contains("event: error"));
    }

    @Test void recordsToolLogsForConversationRecordsWithoutForwardingToClients() throws Exception {
        var response = post("{\"messages\":[],\"message\":\"tool-log\"}");
        assertEquals(200, response.statusCode());
        assertTrue(response.body().contains("event: done"));
        assertFalse(response.body().contains("tool_log"));
        assertFalse(response.body().contains("plan_transit_route"));
        var captor = org.mockito.ArgumentCaptor.forClass(Map.class);
        verify(records).finish(anyString(), anyString(), anyString(), captor.capture(), anyString(), anyString(), anyString(), anyLong(), any(), anyString());
        var logs = (List<?>) captor.getValue().get("tool_logs");
        assertEquals(1, logs.size());
        var log = (Map<?, ?>) logs.get(0);
        assertEquals("plan_transit_route", log.get("name"));
        assertEquals("ok", log.get("status"));
        assertEquals("ok", log.get("result"));
        assertEquals(12L, log.get("duration_ms"));
    }
}
