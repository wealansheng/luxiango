package com.luxiango.chat;

import com.luxiango.common.ChatProperties;
import java.util.List;
import tools.jackson.databind.JsonNode;

public record ChatRequest(List<Message> messages, String message, String resume_token, JsonNode human_input) {
    public record Message(String role, String content) {}

    public boolean valid(ChatProperties p) {
        if (messages == null || messages.size() > p.maxHistoryMessages() || !validText(message, p)) return false;
        if (resume_token != null && !resume_token.matches("[A-Za-z0-9_-]{43}")) return false;
        if (human_input != null && (resume_token == null || !HumanInputContracts.validSubmission(human_input))) return false;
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
