package com.luxiango.service.impl;

import com.luxiango.chat.ChatStatusContract;
import com.luxiango.chat.HumanInputContracts;
import com.luxiango.chat.RouteEventContracts;
import com.luxiango.chat.ToolLogContracts;
import com.luxiango.common.ApiException;
import com.luxiango.config.ChatProperties;
import com.luxiango.dto.ChatStreamDTO;
import com.luxiango.integration.AgentClient;
import com.luxiango.integration.SseReader;
import com.luxiango.service.Access;
import com.luxiango.service.ChatService;
import com.luxiango.service.ConversationService;
import com.luxiango.service.Sessions;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.data.redis.core.script.DefaultRedisScript;
import org.springframework.stereotype.Service;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.ObjectMapper;

import java.io.IOException;
import java.io.InputStream;
import java.net.http.HttpTimeoutException;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Future;
import java.util.concurrent.Semaphore;
import java.util.concurrent.TimeUnit;

/**
 * 对外聊天网关。
 *
 * <p>职责：
 * <ol>
 *   <li>校验公开聊天请求并限制并发；</li>
 *   <li>把请求转发给内部 Agent，并只按白名单转发 Agent 的 SSE 事件；</li>
 *   <li>累计本轮回复、路线、确认卡片和工具日志，写入会话轮次；</li>
 *   <li>把内部 tool_log 事件保存在会话 artifacts 中，不暴露给公开聊天流。</li>
 * </ol>
 */
@Service
public class ChatServiceImpl implements ChatService {
    private static final Logger logger = LoggerFactory.getLogger(ChatServiceImpl.class);

    /** 单条回复正文上限，避免异常模型输出撑大内存和数据库。 */
    private static final int MAX_REPLY_CHARS = 262_144;

    /** 单轮最多保留的工具日志条数，与前端展示上限一致。 */
    private static final int MAX_TOOL_LOGS_PER_TURN = 50;

    /** 解锁脚本：只有仍持有同一个 requestId 时才删除会话锁，避免误删后续请求的锁。 */
    private static final DefaultRedisScript<Long> UNLOCK = new DefaultRedisScript<>(
            "if redis.call('GET',KEYS[1])==ARGV[1] then return redis.call('DEL',KEYS[1]) else return 0 end",
            Long.class);

    private final AgentClient agent;
    private final ObjectMapper json;
    private final ChatProperties properties;
    private final ExecutorService readers;
    private final Semaphore permits;
    private final ConversationService records;
    private final Sessions sessions;

    /** 当前请求的流式状态，由 Servlet 容器线程持有，一次请求一个对象。 */
    private final ThreadLocal<StreamState> state = new ThreadLocal<>();

    /**
     * 一次聊天请求在流式转发过程中的可变状态。
     * 只有读取线程和 Servlet 线程通过队列交互，实际写入均发生在 Servlet 线程。
     */
    private static class StreamState {
        final long started = System.nanoTime();
        final StringBuilder text = new StringBuilder();
        final Map<String, Object> artifacts = new LinkedHashMap<>();
        String conversation;
        String user;
        String turn;
        String request;
        String status = "interrupted";
        String code = "STREAM_INTERRUPTED";
        String message = "回复已中断，请重试。";
        String stage = "gateway";
        long lastSaved = System.nanoTime();
        Long firstToken;
    }

    /**
     * 读取任务与响应线程之间传递的帧和结束信号。
     * 正常完成仍必须收到业务层 done 事件，不能把上游 EOF 当作成功。
     */
    private record Item(SseReader.Frame frame, boolean ended, boolean failed) {
    }

    public ChatServiceImpl(AgentClient agent, ObjectMapper json, ChatProperties properties,
                           ExecutorService readers, ConversationService records, Sessions sessions) {
        this.agent = agent;
        this.json = json;
        this.properties = properties;
        this.readers = readers;
        this.records = records;
        this.sessions = sessions;
        this.permits = new Semaphore(properties.maxConcurrentRequests());
    }

    @Override
    public void chat(HttpServletRequest request, HttpServletResponse response) throws IOException {
        if (response.getHeader("X-Request-ID") == null) {
            response.setHeader("X-Request-ID", UUID.randomUUID().toString());
        }
        if (!properties.ready()) {
            error(response, 503, "NOT_READY", "请先配置 Agent 内部凭据。");
            return;
        }
        if (request.getContentType() == null
                || !request.getContentType().toLowerCase().startsWith("application/json")) {
            error(response, 400, "INVALID_REQUEST", "请使用 JSON 格式发送消息。");
            return;
        }
        if (request.getContentLengthLong() > properties.maxBodyBytes()) {
            error(response, 413, "PAYLOAD_TOO_LARGE", "请求内容过大。");
            return;
        }

        // 即使请求没有 Content-Length，也通过多读一个字节识别超限请求体。
        byte[] body = request.getInputStream().readNBytes(properties.maxBodyBytes() + 1);
        if (body.length > properties.maxBodyBytes()) {
            error(response, 413, "PAYLOAD_TOO_LARGE", "请求内容过大。");
            return;
        }

        ChatStreamDTO payload;
        try {
            payload = json.readValue(body, ChatStreamDTO.class);
            validatePayload(payload);
        } catch (Exception ignored) {
            error(response, 400, "INVALID_REQUEST", "消息格式无效或缺少会话标识。");
            return;
        }

        // 不排队等待执行额度，避免客户端占着连接却迟迟得不到响应。
        if (!permits.tryAcquire()) {
            error(response, 503, "SERVICE_BUSY", "服务繁忙，请稍后重试。");
            return;
        }

        String requestId = response.getHeader("X-Request-ID");
        String lockKey = "lx:chat:lock:" + payload.conversation_id();
        boolean locked = false;
        try {
            locked = Boolean.TRUE.equals(sessions.redis().opsForValue().setIfAbsent(
                    lockKey, requestId, properties.requestTimeout().plusSeconds(30)));
            if (!locked) {
                throw new ApiException(409, "CONVERSATION_BUSY", "当前会话正在回复，请稍后重试。");
            }

            var started = records.begin(payload, requestId);
            var current = new StreamState();
            current.conversation = payload.conversation_id();
            current.user = Access.current().id();
            current.turn = started.turnId();
            current.request = requestId;
            current.stage = "upstream_headers";
            state.set(current);

            var upstream = agent.open(started.agentBody(), requestId);
            try (InputStream input = upstream.body()) {
                if (upstream.statusCode() != 200) {
                    handleUpstreamError(response, upstream.statusCode());
                    return;
                }
                String type = upstream.headers().firstValue("content-type").orElse("");
                if (!type.toLowerCase().startsWith("text/event-stream")) {
                    error(response, 502, "AGENT_UNAVAILABLE", "Agent 未返回有效的流式响应。");
                    return;
                }
                current.stage = "stream";
                proxy(input, response);
            }
        } catch (ApiException ex) {
            error(response, ex.status, ex.code, ex.getMessage());
        } catch (HttpTimeoutException ignored) {
            error(response, 504, "TIMEOUT", "等待 Agent 响应超时。");
        } catch (InterruptedException ignored) {
            Thread.currentThread().interrupt();
        } catch (IOException ignored) {
            if (!response.isCommitted()) {
                error(response, 502, "AGENT_UNAVAILABLE", "Agent 服务连接失败。");
            }
        } finally {
            finishRequest(locked, lockKey, requestId);
        }
    }

    /** 校验公开聊天请求的字段格式和长度，非法时抛出异常由上层转换为 400。 */
    private void validatePayload(ChatStreamDTO payload) {
        if (payload != null && payload.location() != null && !payload.location().valid()) throw new IllegalArgumentException();
        if (payload == null || payload.message() == null || payload.message().isBlank()
                || payload.message().codePointCount(0, payload.message().length()) > properties.maxMessageChars()) {
            throw new IllegalArgumentException();
        }
        UUID.fromString(payload.conversation_id());
        UUID.fromString(payload.client_message_id());
        UUID.fromString(payload.client_request_id());
        if (payload.resume_token() != null && !payload.resume_token().matches("[A-Za-z0-9_-]{43}")) {
            throw new IllegalArgumentException();
        }
        if (payload.human_input() != null
                && (payload.resume_token() == null || !HumanInputContracts.validSubmission(payload.human_input()))) {
            throw new IllegalArgumentException();
        }
    }

    /** Agent 接受请求前仍可返回 HTTP 错误；只对外暴露有限的错误映射，内部鉴权等细节统一隐藏。 */
    private void handleUpstreamError(HttpServletResponse response, int upstreamStatus) throws IOException {
        int status = Set.of(400, 413).contains(upstreamStatus) ? upstreamStatus : 502;
        String code;
        String message;
        if (status == 400) {
            code = "INVALID_REQUEST";
            message = "消息格式无效或上下文过长，请新建对话。";
        } else if (status == 413) {
            code = "PAYLOAD_TOO_LARGE";
            message = "请求内容过大。";
        } else {
            code = "AGENT_UNAVAILABLE";
            message = "Agent 服务暂时不可用，请检查配置。";
        }
        error(response, status, code, message);
    }

    /** 无论正常结束、异常还是断线，都落库当前轮次状态并释放并发额度和会话锁。 */
    private void finishRequest(boolean locked, String lockKey, String requestId) {
        var current = state.get();
        try {
            if (current != null) {
                records.finish(
                        current.turn,
                        current.request,
                        current.text.toString(),
                        current.artifacts,
                        current.status,
                        current.code,
                        current.message,
                        (System.nanoTime() - current.started) / 1_000_000,
                        current.firstToken,
                        current.stage);
                if (!current.status.equals("waiting_input") && !current.code.equals("HITL_VALIDATION")) {
                    records.clearPending(current.conversation);
                }
            }
        } finally {
            state.remove();
            permits.release();
            if (locked) {
                sessions.redis().execute(UNLOCK, List.of(lockKey), requestId);
            }
        }
    }

    /**
     * 把 Agent 的 SSE 流按白名单转发给浏览器。
     * 使用有界队列给上游读取线程施加背压，避免下游卡顿导致内存无限增长。
     */
    private void proxy(InputStream input, HttpServletResponse response) throws IOException, InterruptedException {
        var queue = new ArrayBlockingQueue<Item>(32);
        Future<?> reader = readers.submit(() -> readFrames(input, queue));

        response.setStatus(200);
        response.setContentType("text/event-stream");
        response.setCharacterEncoding("UTF-8");
        response.setHeader("Cache-Control", "no-cache");
        response.setHeader("X-Accel-Buffering", "no");

        long deadline = System.nanoTime() + properties.requestTimeout().toNanos();
        long lastActivity = System.nanoTime();
        try {
            // Agent 接受请求后才提交 SSE 响应头；首条注释立即刷新，让前端及时进入接收状态。
            write(response, ": connected\n\n");
            while (true) {
                long now = System.nanoTime();
                // 同时受整轮截止、上游空闲和心跳间隔约束；发送心跳不会重置上游空闲预算。
                long wait = Math.min(properties.heartbeatInterval().toNanos(),
                        Math.min(deadline - now, properties.idleTimeout().toNanos() - (now - lastActivity)));
                if (wait <= 0) {
                    emit(response, "error", Map.of("code", "TIMEOUT", "message", "本轮回复超时，请重试。"));
                    return;
                }

                Item item = queue.poll(wait, TimeUnit.NANOSECONDS);
                if (item == null) {
                    write(response, ": ping\n\n");
                    continue;
                }
                lastActivity = System.nanoTime();
                if (item.ended()) {
                    // 上游直接 EOF 不等于成功，缺少 done/error 时按流中断处理。
                    emit(response, "error",
                            Map.of("code", "STREAM_INTERRUPTED", "message", "回复连接中断，请重试。"));
                    return;
                }

                SseReader.Frame frame = item.frame();
                if (frame.event().isEmpty() && frame.data().isEmpty()) {
                    write(response, ": ping\n\n");
                    continue;
                }
                if (!forwardFrame(response, frame)) {
                    return;
                }
            }
        } finally {
            // 下游退出后立即取消读取并关闭上游连接，避免后台继续占用资源。
            reader.cancel(true);
            input.close();
        }
    }

    /** 后台读取线程：持续解析 Agent SSE 帧并放入有界队列，结束时放入结束标记。 */
    private void readFrames(InputStream input, ArrayBlockingQueue<Item> queue) {
        try {
            SseReader.read(input, frame -> queue.put(new Item(frame, false, false)));
            queue.put(new Item(null, true, false));
        } catch (IOException e) {
            try {
                queue.put(new Item(null, true, true));
            } catch (InterruptedException interrupted) {
                Thread.currentThread().interrupt();
            }
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
        }
    }

    /**
     * 校验并处理一个上游帧。
     *
     * @return true 继续读取下一帧；false 表示已发送终止事件，应结束本轮
     */
    private boolean forwardFrame(HttpServletResponse response, SseReader.Frame frame) throws IOException {
        try {
            JsonNode data = json.readTree(frame.data());
            if (!validEvent(frame.event(), data)) {
                throw new IllegalArgumentException();
            }

            // 只重建对外字段，不泄露内部线程、原始工具结果或新增私有载荷。
            switch (frame.event()) {
                case "answer_delta" -> emit(response, "answer_delta",
                        Map.of("content", data.get("content").asString()));
                case "status" -> emit(response, "status", ChatStatusContract.status(data));
                case "route" -> emit(response, "route", RouteEventContracts.route(data));
                case "input_required" -> emitInputRequired(response, data);
                case "tool_log" -> {
                    // 工具日志只进入管理后台的会话记录，不转发给公开聊天流。
                    recordToolLog(ToolLogContracts.toolLog(data));
                    return true;
                }
                case "done" -> {
                    emit(response, "done", Map.of());
                    return false;
                }
                case "error" -> {
                    emit(response, "error",
                            Map.of("code", data.get("code").asString(), "message", data.get("message").asString()));
                    return false;
                }
                default -> {
                    return false;
                }
            }
            return true;
        } catch (RuntimeException invalid) {
            // 只记录事件名、请求标识和异常类型，便于终端定位，不能输出帧内容或异常中的原始数据。
            String eventName = frame.event().matches("[a-z_]{1,30}") ? frame.event() : "unknown";
            logger.warn("agent_stream_invalid event={} request_id={} cause={}",
                    eventName, response.getHeader("X-Request-ID"), invalid.getClass().getSimpleName());
            emit(response, "error", Map.of("code", "INVALID_STREAM", "message", "回复数据格式异常，请重试。"));
            return false;
        }
    }

    /** 校验事件类型和基本帧结构，具体字段由对应 Contract 再按白名单重建。 */
    private boolean validEvent(String event, JsonNode data) {
        if (data == null || !data.isObject()) {
            return false;
        }
        return switch (event) {
            case "answer_delta" -> data.has("content") && data.get("content").isString();
            case "input_required" -> HumanInputContracts.validRequest(data);
            case "status", "route", "tool_log" -> true;
            case "done" -> data.isEmpty();
            case "error" -> data.has("code") && data.get("code").isString()
                    && data.has("message") && data.get("message").isString();
            default -> false;
        };
    }

    /** 重建公开的人机确认事件，恢复令牌仍会下发给页面，但不会保存到 artifacts。 */
    private void emitInputRequired(HttpServletResponse response, JsonNode data) throws IOException {
        var output = new LinkedHashMap<String, Object>();
        output.put("question", data.get("question").asString());
        output.put("fields", data.get("fields"));
        output.put("resume_token", data.get("resume_token").asString());
        if (data.has("card")) {
            output.put("card", HumanInputContracts.publicCard(data.get("card")));
        }
        emit(response, "input_required", output);
    }

    /** 写入流式错误；响应头已提交后不能再切换 HTTP 状态。 */
    private void error(HttpServletResponse response, int status, String code, String message) throws IOException {
        var current = state.get();
        if (current != null) {
            current.status = code.equals("TIMEOUT") ? "timeout" : "failed";
            current.code = code;
            current.message = message;
        }
        if (response.isCommitted()) {
            return;
        }
        response.resetBuffer();
        response.setStatus(status);
        response.setContentType("application/json");
        response.setCharacterEncoding("UTF-8");
        write(response, json.writeValueAsString(Map.of("code", code, "message", message)));
    }

    /**
     * 记录一次工具调用日志。
     * 日志只保存在当前轮次 artifacts 中，单轮上限 {@value #MAX_TOOL_LOGS_PER_TURN} 条，
     * 并按一秒节流保存进度，避免高频事件造成过多数据库写入。
     */
    @SuppressWarnings("unchecked")
    private void recordToolLog(Map<String, Object> log) {
        var current = state.get();
        if (current == null) {
            return;
        }

        List<Map<String, Object>> logs;
        if (current.artifacts.get("tool_logs") instanceof List<?> existing) {
            logs = (List<Map<String, Object>>) existing;
        } else {
            logs = new ArrayList<>();
            current.artifacts.put("tool_logs", logs);
        }
        if (logs.size() >= MAX_TOOL_LOGS_PER_TURN) {
            return;
        }
        logs.add(log);
        saveProgressIfNeeded(current);
    }

    /** 统一处理一次对外事件：更新本轮状态、按需落库进度，并写入 SSE 响应。 */
    private void emit(HttpServletResponse response, String event, Map<String, ?> data) throws IOException {
        var current = state.get();
        if (current != null) {
            applyEvent(current, event, data);
            saveProgressIfNeeded(current);
        }
        write(response, "event: " + event + "\ndata: " + json.writeValueAsString(data) + "\n\n");
    }

    /** 根据事件更新当前轮次的内存状态；不负责网络输出。 */
    private void applyEvent(StreamState current, String event, Map<String, ?> data) {
        switch (event) {
            case "answer_delta" -> {
                String delta = String.valueOf(data.get("content"));
                if (current.text.length() + delta.length() > MAX_REPLY_CHARS) {
                    throw new ApiException(502, "OUTPUT_LIMIT", "回复内容过大。");
                }
                current.text.append(delta);
                if (current.firstToken == null) {
                    current.firstToken = (System.nanoTime() - current.started) / 1_000_000;
                }
            }
            case "route" -> RouteEventContracts.remember(current.artifacts, data);
            case "status" -> current.artifacts.put(event, data);
            case "input_required" -> {
                var publicInput = new LinkedHashMap<>(data);
                publicInput.remove("resume_token");
                current.artifacts.put("input_required", publicInput);
                records.savePending(current.conversation, current.user, new LinkedHashMap<>(data));
            }
            case "done" -> {
                current.status = current.artifacts.containsKey("input_required") ? "waiting_input" : "complete";
                current.code = "";
                current.message = "";
                current.stage = "";
            }
            case "error" -> {
                current.code = String.valueOf(data.get("code"));
                current.message = String.valueOf(data.get("message"));
                current.status = current.code.equals("TIMEOUT") ? "timeout" : "failed";
            }
            default -> {
                // 其他事件不修改轮次状态，只原样输出。
            }
        }
    }

    /** 至少间隔一秒才把当前回复和 artifacts 写入数据库，减少流式过程中的写库次数。 */
    private void saveProgressIfNeeded(StreamState current) {
        if (System.nanoTime() - current.lastSaved > Duration.ofSeconds(1).toNanos()) {
            records.progress(current.turn, current.request, current.text.toString(), current.artifacts);
            current.lastSaved = System.nanoTime();
        }
    }

    private void write(HttpServletResponse response, String text) throws IOException {
        // 每帧主动刷新，避免容器输出缓冲让增量回复变成一次性显示。
        response.getOutputStream().write(text.getBytes(StandardCharsets.UTF_8));
        response.flushBuffer();
    }
}
