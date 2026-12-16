package com.luxiango.dto;
import tools.jackson.databind.JsonNode;
import java.util.List;
public record ChatStreamDTO(String conversation_id,String client_message_id,String client_request_id,String message,
                            String resume_token,JsonNode human_input,List<?> messages) {}
