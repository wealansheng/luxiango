package com.luxiango.service.impl;

import com.luxiango.common.ApiException;
import com.luxiango.chat.RouteEventContracts;
import com.luxiango.config.ChatProperties;
import com.luxiango.mapper.Db;
import com.luxiango.dto.AgentChatDTO;
import com.luxiango.dto.ChatStreamDTO;
import com.luxiango.dto.ConversationDTO;
import com.luxiango.mapper.ConversationMapper;
import com.luxiango.service.Access;
import com.luxiango.service.ConversationService;
import com.luxiango.service.Sessions;
import com.luxiango.vo.ConversationVO;
import com.luxiango.vo.IdVO;
import com.luxiango.vo.PageVO;
import com.luxiango.vo.SuccessVO;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import tools.jackson.databind.ObjectMapper;

import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.Set;

/**
 * 会话与轮次服务：负责创建/重命名/删除会话、读取会话详情、开始一轮请求以及保存流式进度。
 *
 * <p>普通用户接口会校验会话归属；管理后台接口额外要求 {@code chat:content:read} 权限。
 * 工具调用日志（artifacts.tool_logs）只在管理后台详情中返回，普通用户的会话详情会被移除。
 */
@Service
public class ConversationServiceImpl implements ConversationService {
    private final ConversationMapper mapper;
    private final Sessions sessions;
    private final ChatProperties limits;
    private final Access access;
    private final ObjectMapper json;

    public ConversationServiceImpl(ConversationMapper mapper, Sessions sessions,
                                   ChatProperties limits, Access access, ObjectMapper json) {
        this.mapper = mapper;
        this.sessions = sessions;
        this.limits = limits;
        this.access = access;
        this.json = json;
    }

    @Override
    public PageVO<Map<String, Object>> list(String q, int page, int size) {
        return mapper.userList(Access.current().id(), q, page, size);
    }

    @Override
    @Transactional
    public IdVO create(ConversationDTO dto) {
        mapper.lockUser(Access.current().id());
        String id = Db.id();
        String title = dto.title() == null ? "新对话" : title(dto.title());
        mapper.create(id, Access.current().id(), title);
        return new IdVO(id);
    }

    /** 校验并规范化会话标题，空标题或超长标题直接拒绝。 */
    private String title(String value) {
        if (value == null || value.isBlank() || value.length() > 100) {
            throw ApiException.bad("会话标题须为 1–100 个字符。");
        }
        return value.strip();
    }

    @Override
    public ConversationVO detail(String id, boolean admin) {
        if (admin) {
            access.require("chat:content:read");
        } else {
            mapper.owned(id, Access.current().id(), false);
        }
        var conversation = admin ? mapper.adminGet(id)
                : mapper.owned(id, Access.current().id(), false);
        var turns = mapper.turns(id);
        for (var turn : turns) {
            var artifacts = mapper.object(String.valueOf(turn.get("artifacts")));
            if (Set.of("complete", "waiting_input").contains(String.valueOf(turn.get("status")))) {
                RouteEventContracts.restoreLegacyRoutes(artifacts, json);
            }
            // 工具调用日志只在管理后台按权限展示，不通过普通用户会话接口暴露。
            if (!admin) {
                artifacts.remove("tool_logs");
            }
            turn.put("artifacts", artifacts);
            if (turn.get("human_submission") != null) {
                turn.put("human_submission", mapper.object(String.valueOf(turn.get("human_submission"))));
            }
        }

        // 普通用户详情会带出当前仍有效的确认卡片；管理后台不会看到恢复令牌。
        Map<String, Object> pending = Map.of();
        if (!admin) {
            String value = sessions.redis().opsForValue().get("lx:pending:" + id);
            if (value != null) {
                var saved = mapper.object(value);
                if (Access.current().id().equals(saved.get("user_id"))) {
                    @SuppressWarnings("unchecked")
                    var input = (Map<String, Object>) saved.get("input");
                    pending = input;
                }
            }
        }
        return new ConversationVO(conversation, turns, pending);
    }

    @Override
    @Transactional
    public SuccessVO rename(String id, ConversationDTO dto) {
        mapper.owned(id, Access.current().id(), true);
        mapper.rename(id, title(dto.title()));
        return new SuccessVO();
    }

    @Override
    @Transactional
    public SuccessVO delete(String id, boolean admin) {
        if (admin) {
            access.require("chat:session:delete");
            mapper.adminGet(id);
        } else {
            mapper.owned(id, Access.current().id(), true);
        }
        if (mapper.active(id)) {
            throw new ApiException(409, "CONVERSATION_BUSY", "请等待当前回复结束后再删除。");
        }
        mapper.delete(id);
        clearPending(id);
        return new SuccessVO();
    }

    /**
     * 开始一轮聊天：校验幂等请求、恢复凭据和历史长度，创建或复用轮次并写入请求记录。
     *
     * @return 轮次 ID 和发送给 Agent 的 JSON 请求体
     */
    @Override
    @Transactional
    public Started begin(ChatStreamDTO dto, String requestId) {
        var user = Access.current();
        mapper.lockUser(user.id());
        mapper.owned(dto.conversation_id(), user.id(), true);
        if (mapper.duplicate(user.id(), dto.client_request_id())) {
            throw new ApiException(409, "DUPLICATE_REQUEST", "请求已提交，请从历史会话查看结果。");
        }
        verifyResumeToken(dto, user.id());

        var history = new ArrayList<AgentChatDTO.Message>();
        for (var turn : mapper.history(dto.conversation_id())) {
            history.add(new AgentChatDTO.Message("user", (String) turn.get("user_text")));
            history.add(new AgentChatDTO.Message("assistant", (String) turn.get("assistant_text")));
        }
        var agent = new AgentChatDTO(history, dto.message(), dto.resume_token(), dto.human_input(), dto.location());
        if (!agent.valid(limits)) {
            throw ApiException.bad("消息无效或会话已超出上下文限制，请新建对话。");
        }

        String turnId;
        var prior = mapper.existingTurn(dto.conversation_id(), dto.client_message_id());
        if (prior.isEmpty()) {
            turnId = Db.id();
            mapper.insertTurn(turnId, dto.conversation_id(), dto.client_message_id(), dto.message(),
                    dto.human_input() == null ? null : mapper.json(dto.human_input()), requestId);
        } else {
            var turn = prior.getFirst();
            turnId = (String) turn.get("id");
            if (!Set.of("failed", "interrupted", "timeout").contains(turn.get("status"))
                    || !mapper.lastTurn(turnId, dto.conversation_id())
                    || !dto.message().equals(turn.get("user_text"))) {
                throw new ApiException(409, "TURN_NOT_RETRYABLE", "只能重试最后一条失败消息。");
            }
            mapper.retryTurn(turnId, requestId);
        }
        mapper.insertRequest(requestId, dto.client_request_id(), user.id(), dto.conversation_id(), turnId);
        mapper.touch(dto.conversation_id(), dto.message());
        return new Started(turnId, mapper.json(agent).getBytes(StandardCharsets.UTF_8));
    }

    /** 校验恢复凭据是否存在且属于当前用户；凭据只在保存的结构化请求里使用，不信任客户端自报线程。 */
    private void verifyResumeToken(ChatStreamDTO dto, String userId) {
        if (dto.resume_token() == null) {
            return;
        }
        String encoded = sessions.redis().opsForValue().get("lx:pending:" + dto.conversation_id());
        if (encoded == null) {
            throw new ApiException(400, "HITL_EXPIRED", "本次信息确认已过期，请重新发送需求。");
        }
        var saved = mapper.object(encoded);
        @SuppressWarnings("unchecked")
        var input = (Map<String, Object>) saved.get("input");
        if (!userId.equals(saved.get("user_id")) || !dto.resume_token().equals(input.get("resume_token"))) {
            throw ApiException.forbidden();
        }
    }

    @Override
    public void progress(String turn, String request, String text, Map<String, Object> artifacts) {
        mapper.progress(turn, request, text, mapper.json(artifacts));
    }

    @Override
    @Transactional
    public void finish(String turn, String request, String text, Map<String, Object> artifacts,
                       String status, String code, String message, long duration, Long firstToken, String stage) {
        mapper.finish(turn, request, text, mapper.json(artifacts), status, code, message, duration, firstToken, stage);
    }

    @Override
    public void savePending(String conversation, String user, Map<String, Object> input) {
        // 确认凭据在 Redis 中短期保存，前端只能看到恢复令牌，内部线程信息留在服务端。
        sessions.redis().opsForValue().set(
                "lx:pending:" + conversation,
                mapper.json(Map.of("user_id", user, "input", input)),
                Duration.ofMinutes(15));
    }

    @Override
    public void clearPending(String conversation) {
        sessions.redis().delete("lx:pending:" + conversation);
    }
}
