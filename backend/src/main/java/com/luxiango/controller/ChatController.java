package com.luxiango.controller;
import com.luxiango.service.ChatService;
import jakarta.servlet.http.*;
import org.springframework.web.bind.annotation.*;
import java.io.IOException;
@RestController
public class ChatController {
    private final ChatService service;
    public ChatController(ChatService service) { this.service=service; }
    @PostMapping("/api/v1/chat/stream") public void chat(HttpServletRequest request,HttpServletResponse response) throws IOException { service.chat(request,response); }
}
