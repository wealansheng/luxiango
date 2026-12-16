package com.luxiango.service.impl;

import com.luxiango.chat.*;
import com.luxiango.common.*;
import com.luxiango.dto.ChatStreamDTO;
import com.luxiango.service.*;
import org.springframework.stereotype.Service;
import org.springframework.data.redis.core.script.DefaultRedisScript;
import java.time.Duration;
import java.util.*;

import com.luxiango.config.ChatProperties;
import com.luxiango.integration.AgentClient;
import com.luxiango.integration.SseReader;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RestController;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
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

/** 对外聊天网关：校验请求、限制并发，按白名单转发 Agent 的 SSE 业务事件。 */
@Service
public class ChatServiceImpl implements ChatService {
    private static final Logger logger = LoggerFactory.getLogger(ChatServiceImpl.class);
    private final AgentClient agent;
    private final ObjectMapper json;
    private final ChatProperties properties;
    private final ExecutorService readers;
    private final Semaphore permits;
    private final ConversationService records;
    private final Sessions sessions;
    private final ThreadLocal<StreamState> state=new ThreadLocal<>();
    private static final DefaultRedisScript<Long> UNLOCK=new DefaultRedisScript<>("if redis.call('GET',KEYS[1])==ARGV[1] then return redis.call('DEL',KEYS[1]) else return 0 end",Long.class);
    private static class StreamState {
        final long started=System.nanoTime();
        final StringBuilder text=new StringBuilder();
        final Map<String,Object> artifacts=new LinkedHashMap<>();
        String conversation,user,turn,request,status="interrupted",code="STREAM_INTERRUPTED",message="回复已中断，请重试。",stage="gateway";
        long lastSaved=System.nanoTime(); Long firstToken;
    }
    // 读取任务与响应线程间传递帧和连接结束信号；正常完成仍必须收到业务 done 事件。
    private record Item(SseReader.Frame frame, boolean ended, boolean failed) {}

    public ChatServiceImpl(AgentClient agent, ObjectMapper json, ChatProperties properties, ExecutorService readers, ConversationService records,Sessions sessions) {
        this.agent = agent;
        this.records=records;this.sessions=sessions;
        this.json = json;
        this.properties = properties;
        this.readers = readers;
        this.permits = new Semaphore(properties.maxConcurrentRequests());
    }

    public void chat(HttpServletRequest request, HttpServletResponse response) throws IOException {
        if(response.getHeader("X-Request-ID")==null) response.setHeader("X-Request-ID",UUID.randomUUID().toString());
        if (!properties.ready()) { error(response, 503, "NOT_READY", "请先配置 Agent 内部凭据。"); return; }
        if (request.getContentType() == null || !request.getContentType().toLowerCase().startsWith("application/json")) {
            error(response, 400, "INVALID_REQUEST", "请使用 JSON 格式发送消息。"); return;
        }
        if (request.getContentLengthLong() > properties.maxBodyBytes()) {
            error(response, 413, "PAYLOAD_TOO_LARGE", "请求内容过大。"); return;
        }
        // 即使请求没有 Content-Length，也通过多读一个字节识别超限请求体。
        byte[] body = request.getInputStream().readNBytes(properties.maxBodyBytes() + 1);
        if (body.length > properties.maxBodyBytes()) { error(response, 413, "PAYLOAD_TOO_LARGE", "请求内容过大。"); return; }
        ChatStreamDTO payload;
        try {
            payload=json.readValue(body,ChatStreamDTO.class);
            if(payload==null || payload.message()==null || payload.message().isBlank() || payload.message().codePointCount(0,payload.message().length())>properties.maxMessageChars()) throw new IllegalArgumentException();
            UUID.fromString(payload.conversation_id());UUID.fromString(payload.client_message_id());UUID.fromString(payload.client_request_id());
            if(payload.resume_token()!=null && !payload.resume_token().matches("[A-Za-z0-9_-]{43}")) throw new IllegalArgumentException();
            if(payload.human_input()!=null && (payload.resume_token()==null || !HumanInputContracts.validSubmission(payload.human_input()))) throw new IllegalArgumentException();
        } catch(Exception ignored) { error(response,400,"INVALID_REQUEST","消息格式无效或缺少会话标识。");return; }
        // 不排队等待执行额度，避免客户端占着连接却迟迟得不到响应。
        if (!permits.tryAcquire()) { error(response, 503, "SERVICE_BUSY", "服务繁忙，请稍后重试。"); return; }
        String requestId=response.getHeader("X-Request-ID"), lock="lx:chat:lock:"+payload.conversation_id();
        boolean locked=false;
        try {
            locked=Boolean.TRUE.equals(sessions.redis().opsForValue().setIfAbsent(lock,requestId,properties.requestTimeout().plusSeconds(30)));
            if(!locked) throw new ApiException(409,"CONVERSATION_BUSY","当前会话正在回复，请稍后重试。");
            var started=records.begin(payload,requestId);
            var current=new StreamState();current.conversation=payload.conversation_id();current.user=Access.current().id();current.turn=started.turnId();current.request=requestId;
            state.set(current);current.stage="upstream_headers";
            var upstream = agent.open(started.agentBody(),requestId);
            try (InputStream input = upstream.body()) {
                if (upstream.statusCode() != 200) {
                    // Agent 接受请求前仍可返回 HTTP 错误；内部鉴权等细节统一映射为上游不可用。
                    int status = Set.of(400, 413).contains(upstream.statusCode()) ? upstream.statusCode() : 502;
                    error(response, status, status == 400 ? "INVALID_REQUEST" : status == 413 ? "PAYLOAD_TOO_LARGE" : "AGENT_UNAVAILABLE",
                            status == 400 ? "消息格式无效或上下文过长，请新建对话。" : status == 413 ? "请求内容过大。" : "Agent 服务暂时不可用，请检查配置。");
                    return;
                }
                String type = upstream.headers().firstValue("content-type").orElse("");
                if (!type.toLowerCase().startsWith("text/event-stream")) {
                    error(response, 502, "AGENT_UNAVAILABLE", "Agent 未返回有效的流式响应。"); return;
                }
                state.get().stage="stream";proxy(input,response);
            }
        } catch(ApiException ex) {
            error(response,ex.status,ex.code,ex.getMessage());
        } catch (HttpTimeoutException ignored) {
            error(response, 504, "TIMEOUT", "等待 Agent 响应超时。");
        } catch (InterruptedException ignored) {
            Thread.currentThread().interrupt();
        } catch (IOException ignored) {
            if (!response.isCommitted()) error(response, 502, "AGENT_UNAVAILABLE", "Agent 服务连接失败。");
        } finally {
            var current=state.get();
            try {
                if(current!=null) {
                    records.finish(current.turn,current.request,current.text.toString(),current.artifacts,current.status,current.code,current.message,
                        (System.nanoTime()-current.started)/1_000_000,current.firstToken,current.stage);
                    if(!current.status.equals("waiting_input") && !current.code.equals("HITL_VALIDATION")) records.clearPending(current.conversation);
                }
            } finally {
                state.remove();permits.release();
                if(locked) sessions.redis().execute(UNLOCK,List.of(lock),requestId);
            }
        }
    }

    private void proxy(InputStream input, HttpServletResponse response) throws IOException, InterruptedException {
        // 有界队列提供背压，避免上游过快或下游过慢时无限缓存流内容。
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
            // Agent 接受请求后才提交 SSE 响应头；首条注释立即刷新，让前端及时进入接收状态。
            write(response, ": connected\n\n");
            while (true) {
                long now = System.nanoTime();
                // 同时受整轮截止、上游空闲和心跳间隔约束；发送心跳不会重置上游空闲预算。
                long wait = Math.min(properties.heartbeatInterval().toNanos(),
                        Math.min(deadline - now, properties.idleTimeout().toNanos() - (now - lastActivity)));
                if (wait <= 0) {
                    emit(response, "error", Map.of("code", "TIMEOUT", "message", "本轮回复超时，请重试。")); return;
                }
                Item item = queue.poll(wait, TimeUnit.NANOSECONDS);
                if (item == null) { write(response, ": ping\n\n"); continue; }
                lastActivity = System.nanoTime();
                if (item.ended()) {
                    // 上游直接 EOF 不等于成功，缺少 done/error 时按流中断处理。
                    emit(response, "error", Map.of("code", "STREAM_INTERRUPTED", "message", "回复连接中断，请重试。")); return;
                }
                SseReader.Frame frame = item.frame();
                if (frame.event().isEmpty() && frame.data().isEmpty()) { write(response, ": ping\n\n"); continue; }
                try {
                    var data = json.readTree(frame.data());
                    boolean valid = data != null && data.isObject() && switch (frame.event()) {
                        case "answer_delta" -> data.has("content") && data.get("content").isString();
                        case "input_required" -> validInputRequired(data);
                        case "status", "route", "tool_log" -> true; // 具体载荷在下方进行限额校验并重建。
                        case "done" -> data.isEmpty();
                        case "error" -> data.has("code") && data.get("code").isString()
                                && data.has("message") && data.get("message").isString();
                        default -> false;
                    };
                    if (!valid) throw new IllegalArgumentException();
                    // 只重建对外字段，不泄露内部线程、原始工具结果或新增的私有载荷。
                    if (frame.event().equals("answer_delta")) emit(response, "answer_delta", Map.of("content", data.get("content").asString()));
                    else if (frame.event().equals("status")) emit(response, "status", ChatStatusContract.status(data));
                    else if (frame.event().equals("route")) emit(response, "route", RouteEventContracts.route(data));
                    else if (frame.event().equals("input_required")) {
                        var output = new java.util.LinkedHashMap<String, Object>();
                        output.put("question", data.get("question").asString()); output.put("fields", data.get("fields"));
                        output.put("resume_token", data.get("resume_token").asString());
                        if (data.has("card")) output.put("card", HumanInputContracts.publicCard(data.get("card")));
                        emit(response, "input_required", output);
                    }
                    else if (frame.event().equals("tool_log")) {
                        // 工具日志只进入管理后台的会话记录，不转发给公开聊天流。
                        recordToolLog(ToolLogContracts.toolLog(data));
                        continue;
                    }
                    else if (frame.event().equals("done")) { emit(response, "done", Map.of()); return; }
                    else { emit(response, "error", Map.of("code", data.get("code").asString(), "message", data.get("message").asString())); return; }
                } catch (RuntimeException invalid) {
                    // 只记录事件名、请求标识和异常类型，便于终端定位，不能输出帧内容或异常中的原始数据。
                    String eventName = frame.event().matches("[a-z_]{1,30}") ? frame.event() : "unknown";
                    logger.warn("agent_stream_invalid event={} request_id={} cause={}",
                            eventName, response.getHeader("X-Request-ID"), invalid.getClass().getSimpleName());
                    emit(response, "error", Map.of("code", "INVALID_STREAM", "message", "回复数据格式异常，请重试。")); return;
                }
            }
        } finally {
            // 下游退出后立即取消读取并关闭上游连接，避免后台继续占用资源。
            reader.cancel(true);
            input.close();
        }
    }

    private boolean validInputRequired(JsonNode data) {
        return HumanInputContracts.validRequest(data);
    }

    private void error(HttpServletResponse response, int status, String code, String message) throws IOException {
        // 响应头已提交后不能再切换 HTTP 状态，流内错误由 proxy 通过 error 事件表达。
        var current=state.get();
        if(current!=null) {current.status=code.equals("TIMEOUT")?"timeout":"failed";current.code=code;current.message=message;}
        if (response.isCommitted()) return;
        response.resetBuffer();
        response.setStatus(status);
        response.setContentType("application/json");
        response.setCharacterEncoding("UTF-8");
        write(response, json.writeValueAsString(Map.of("code", code, "message", message)));
    }

    @SuppressWarnings("unchecked")
    private void recordToolLog(Map<String,Object> log) {
        var current=state.get();
        if(current==null) return;
        List<Map<String,Object>> logs;
        if(current.artifacts.get("tool_logs") instanceof List<?> existing) logs=(List<Map<String,Object>>)existing;
        else { logs=new ArrayList<>();current.artifacts.put("tool_logs",logs); }
        if(logs.size()>=50) return;
        logs.add(log);
        if(System.nanoTime()-current.lastSaved>Duration.ofSeconds(1).toNanos()) {
            records.progress(current.turn,current.request,current.text.toString(),current.artifacts);
            current.lastSaved=System.nanoTime();
        }
    }

    private void emit(HttpServletResponse response, String event, Map<String, ?> data) throws IOException {
        var current=state.get();
        if(current!=null) {
            switch(event) {
                case "answer_delta" -> {
                    String delta=String.valueOf(data.get("content"));
                    if(current.text.length()+delta.length()>262144) throw new ApiException(502,"OUTPUT_LIMIT","回复内容过大。");
                    current.text.append(delta);
                    if(current.firstToken==null) current.firstToken=(System.nanoTime()-current.started)/1_000_000;
                }
                case "route","status" -> current.artifacts.put(event,data);
                case "input_required" -> {
                    var publicInput=new LinkedHashMap<>(data);publicInput.remove("resume_token");current.artifacts.put("input_required",publicInput);
                    records.savePending(current.conversation,current.user,new LinkedHashMap<>(data));
                }
                case "done" -> { current.status=current.artifacts.containsKey("input_required")?"waiting_input":"complete";current.code="";current.message="";current.stage=""; }
                case "error" -> { current.code=String.valueOf(data.get("code"));current.message=String.valueOf(data.get("message"));current.status=current.code.equals("TIMEOUT")?"timeout":"failed"; }
                default -> { }
            }
            if(System.nanoTime()-current.lastSaved>Duration.ofSeconds(1).toNanos()) { records.progress(current.turn,current.request,current.text.toString(),current.artifacts);current.lastSaved=System.nanoTime(); }
        }
        write(response, "event: " + event + "\ndata: " + json.writeValueAsString(data) + "\n\n");
    }

    private void write(HttpServletResponse response, String text) throws IOException {
        // 每帧主动刷新，避免容器输出缓冲让增量回复变成一次性显示。
        response.getOutputStream().write(text.getBytes(StandardCharsets.UTF_8));
        response.flushBuffer();
    }
}
