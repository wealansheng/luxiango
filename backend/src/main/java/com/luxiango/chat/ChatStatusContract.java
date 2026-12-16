package com.luxiango.chat;

import tools.jackson.databind.JsonNode;
import java.util.Map;

/** Only public reply progress is forwarded; internal agent stages stay private. */
public final class ChatStatusContract {
    public static Map<String,Object> status(JsonNode data) {
        var stage=data.get("stage");var message=data.get("message");
        if(stage==null || !stage.isString() || !stage.asString().equals("answer")
                || message==null || !message.isString() || message.asString().length()>160)
            throw new IllegalArgumentException("Invalid status event");
        return Map.of("stage","answer","message",message.asString());
    }
    private ChatStatusContract() {}
}
