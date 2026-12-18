package com.luxiango.dto;

import com.luxiango.config.ChatProperties;
import com.luxiango.chat.HumanInputContracts;
import java.util.List;
import tools.jackson.databind.JsonNode;

/** 对外聊天请求；历史只允许用户与助手文本，恢复凭据和表单按需携带。 */
public record AgentChatDTO(List<Message> messages, String message, String resume_token, JsonNode human_input, LocationDTO location) {
    public AgentChatDTO(List<Message> messages, String message, String resume_token, JsonNode human_input) {
        this(messages,message,resume_token,human_input,null);
    }
    public record Message(String role, String content) {}

    public boolean valid(ChatProperties p) {
        if (location != null && !location.valid()) return false;
        // 表单不能脱离暂停会话单独提交；具体选项是否合法由 Agent 的检查点再次校验。
        if (messages == null || messages.size() > p.maxHistoryMessages() || !validText(message, p)) return false;
        if (resume_token != null && !resume_token.matches("[A-Za-z0-9_-]{43}")) return false;
        if (human_input != null && (resume_token == null || !HumanInputContracts.validSubmission(human_input))) return false;
        // 按 Unicode 码点计数，使中文及 emoji 的长度预算与 Python 端保持一致。
        long chars = message.codePointCount(0, message.length());
        for (Message entry : messages) {
            if (entry == null || !("user".equals(entry.role()) || "assistant".equals(entry.role()))
                    || !validText(entry.content(), p)) return false;
            chars += entry.content().codePointCount(0, entry.content().length());
        }
        return chars <= p.maxContextChars();
    }

    private static boolean validText(String text, ChatProperties p) {
        return text != null && !text.isBlank() && text.codePointCount(0, text.length()) <= p.maxMessageChars();
    }
}
