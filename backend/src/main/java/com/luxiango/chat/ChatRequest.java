package com.luxiango.chat;

import com.luxiango.common.ChatProperties;
import java.util.List;

public record ChatRequest(List<Message> messages, String message) {
    public record Message(String role, String content) {}

    public boolean valid(ChatProperties p) {
        if (messages == null || messages.size() > p.maxHistoryMessages() || !validText(message, p)) return false;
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
