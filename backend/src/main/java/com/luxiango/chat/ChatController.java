package com.luxiango.chat;

import com.luxiango.common.ChatProperties;
import com.luxiango.integration.AgentClient;
import com.luxiango.integration.SseReader;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RestController;
import tools.jackson.databind.ObjectMapper;
import tools.jackson.databind.JsonNode;

import java.io.IOException;
import java.io.InputStream;
import java.net.http.HttpTimeoutException;
import java.nio.charset.StandardCharsets;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Future;
import java.util.concurrent.Semaphore;
import java.util.concurrent.TimeUnit;

@RestController
public class ChatController {
    private final AgentClient agent;
    private final ObjectMapper json;
    private final ChatProperties properties;
    private final ExecutorService readers;
    private final Semaphore permits;
    private record Item(SseReader.Frame frame, boolean ended, boolean failed) {}

    public ChatController(AgentClient agent, ObjectMapper json, ChatProperties properties, ExecutorService readers) {
        this.agent = agent;
        this.json = json;
        this.properties = properties;
        this.readers = readers;
        this.permits = new Semaphore(properties.maxConcurrentRequests());
    }

    @PostMapping("/api/v1/chat/stream")
    public void chat(HttpServletRequest request, HttpServletResponse response) throws IOException {
        response.setHeader("X-Request-ID", UUID.randomUUID().toString());
        if (!properties.ready()) { error(response, 503, "NOT_READY", "请先配置 Agent 内部凭据。"); return; }
        if (request.getContentType() == null || !request.getContentType().toLowerCase().startsWith("application/json")) {
            error(response, 400, "INVALID_REQUEST", "请使用 JSON 格式发送消息。"); return;
        }
        if (request.getContentLengthLong() > properties.maxBodyBytes()) {
            error(response, 413, "PAYLOAD_TOO_LARGE", "请求内容过大。"); return;
        }
        byte[] body = request.getInputStream().readNBytes(properties.maxBodyBytes() + 1);
        if (body.length > properties.maxBodyBytes()) { error(response, 413, "PAYLOAD_TOO_LARGE", "请求内容过大。"); return; }
        try {
            ChatRequest payload = json.readValue(body, ChatRequest.class);
            if (payload == null || !payload.valid(properties)) throw new IllegalArgumentException();
        } catch (Exception ignored) {
            error(response, 400, "INVALID_REQUEST", "消息格式无效或超出上下文限制，请缩短消息或新建对话。"); return;
        }
        if (!permits.tryAcquire()) { error(response, 503, "SERVICE_BUSY", "服务繁忙，请稍后重试。"); return; }
        try {
            var upstream = agent.open(body);
            try (InputStream input = upstream.body()) {
                if (upstream.statusCode() != 200) {
                    int status = Set.of(400, 413).contains(upstream.statusCode()) ? upstream.statusCode() : 502;
                    error(response, status, status == 400 ? "INVALID_REQUEST" : status == 413 ? "PAYLOAD_TOO_LARGE" : "AGENT_UNAVAILABLE",
                            status == 400 ? "消息格式无效或上下文过长，请新建对话。" : status == 413 ? "请求内容过大。" : "Agent 服务暂时不可用，请检查配置。");
                    return;
                }
                String type = upstream.headers().firstValue("content-type").orElse("");
                if (!type.toLowerCase().startsWith("text/event-stream")) {
                    error(response, 502, "AGENT_UNAVAILABLE", "Agent 未返回有效的流式响应。"); return;
                }
                proxy(input, response);
            }
        } catch (HttpTimeoutException ignored) {
            error(response, 504, "TIMEOUT", "等待 Agent 响应超时。");
        } catch (InterruptedException ignored) {
            Thread.currentThread().interrupt();
        } catch (IOException ignored) {
            if (!response.isCommitted()) error(response, 502, "AGENT_UNAVAILABLE", "Agent 服务连接失败。");
        } finally {
            permits.release();
        }
    }

    private void proxy(InputStream input, HttpServletResponse response) throws IOException, InterruptedException {
        var queue = new ArrayBlockingQueue<Item>(32);
        Future<?> reader = readers.submit(() -> {
            try {
                SseReader.read(input, frame -> queue.put(new Item(frame, false, false)));
                queue.put(new Item(null, true, false));
            } catch (IOException e) {
                try { queue.put(new Item(null, true, true)); } catch (InterruptedException interrupted) { Thread.currentThread().interrupt(); }
            } catch (InterruptedException e) { Thread.currentThread().interrupt(); }
        });
        response.setStatus(200);
        response.setContentType("text/event-stream");
        response.setCharacterEncoding("UTF-8");
        response.setHeader("Cache-Control", "no-cache");
        response.setHeader("X-Accel-Buffering", "no");
        long deadline = System.nanoTime() + properties.requestTimeout().toNanos();
        long lastActivity = System.nanoTime();
        try {
            // Commit only after the Agent has accepted the request; flush even before model output.
            write(response, ": connected\n\n");
            while (true) {
                long now = System.nanoTime();
                long wait = Math.min(properties.heartbeatInterval().toNanos(),
                        Math.min(deadline - now, properties.idleTimeout().toNanos() - (now - lastActivity)));
                if (wait <= 0) {
                    emit(response, "error", Map.of("code", "TIMEOUT", "message", "本轮回复超时，请重试。")); return;
                }
                Item item = queue.poll(wait, TimeUnit.NANOSECONDS);
                if (item == null) { write(response, ": ping\n\n"); continue; }
                lastActivity = System.nanoTime();
                if (item.ended()) {
                    emit(response, "error", Map.of("code", "STREAM_INTERRUPTED", "message", "回复连接中断，请重试。")); return;
                }
                SseReader.Frame frame = item.frame();
                if (frame.event().isEmpty() && frame.data().isEmpty()) { write(response, ": ping\n\n"); continue; }
                try {
                    var data = json.readTree(frame.data());
                    boolean valid = data != null && data.isObject() && switch (frame.event()) {
                        case "answer_delta" -> data.has("content") && data.get("content").isString();
                        case "input_required" -> validInputRequired(data);
                        case "done" -> data.isEmpty();
                        case "error" -> data.has("code") && data.get("code").isString()
                                && data.has("message") && data.get("message").isString();
                        default -> false;
                    };
                    if (!valid) throw new IllegalArgumentException();
                    // Rebuild only public fields; never forward extra internal payloads.
                    if (frame.event().equals("answer_delta")) emit(response, "answer_delta", Map.of("content", data.get("content").asString()));
                    else if (frame.event().equals("input_required")) {
                        var output = new java.util.LinkedHashMap<String, Object>();
                        output.put("question", data.get("question").asString()); output.put("fields", data.get("fields"));
                        output.put("resume_token", data.get("resume_token").asString());
                        if (data.has("card")) output.put("card", HumanInputContracts.publicCard(data.get("card")));
                        emit(response, "input_required", output);
                    }
                    else if (frame.event().equals("done")) { emit(response, "done", Map.of()); return; }
                    else { emit(response, "error", Map.of("code", data.get("code").asString(), "message", data.get("message").asString())); return; }
                } catch (RuntimeException invalid) {
                    emit(response, "error", Map.of("code", "INVALID_STREAM", "message", "回复数据格式异常，请重试。")); return;
                }
            }
        } finally {
            reader.cancel(true);
            input.close();
        }
    }

    private boolean validInputRequired(JsonNode data) {
        if (!data.has("question") || !data.get("question").isString()
                || !data.has("resume_token") || !data.get("resume_token").isString()
                || !data.get("resume_token").asString().matches("[A-Za-z0-9_-]{43}")
                || !data.has("fields") || !data.get("fields").isArray()
                || data.get("fields").isEmpty() || data.get("fields").size() > 3) return false;
        for (var field : data.get("fields")) {
            if (!field.isString() || !Set.of("city", "origin", "destination").contains(field.asString())) return false;
        }
        return true;
    }

    private void error(HttpServletResponse response, int status, String code, String message) throws IOException {
        if (response.isCommitted()) return;
        response.resetBuffer();
        response.setStatus(status);
        response.setContentType("application/json");
        response.setCharacterEncoding("UTF-8");
        write(response, json.writeValueAsString(Map.of("code", code, "message", message)));
    }

    private void emit(HttpServletResponse response, String event, Map<String, ?> data) throws IOException {
        write(response, "event: " + event + "\ndata: " + json.writeValueAsString(data) + "\n\n");
    }

    private void write(HttpServletResponse response, String text) throws IOException {
        response.getOutputStream().write(text.getBytes(StandardCharsets.UTF_8));
        response.flushBuffer();
    }
}
