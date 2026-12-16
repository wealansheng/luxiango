package com.luxiango.controller;
import com.luxiango.common.Permission;
import com.luxiango.dto.FilterDTO;
import com.luxiango.service.*;
import com.luxiango.vo.*;
import org.springframework.web.bind.annotation.*;
import java.util.*;

@RestController
@RequestMapping("/api/admin/v1")
public class OperationsController {
    private final OperationsService service;private final ConversationService conversations;private final Sessions sessions;
    public OperationsController(OperationsService service,ConversationService conversations,Sessions sessions) { this.service=service;this.conversations=conversations;this.sessions=sessions; }
    @GetMapping("/dashboard") @Permission("dashboard:view") public Map<String,Object> dashboard(@ModelAttribute FilterDTO filter) { return service.statistics(filter); }
    @GetMapping("/usage") @Permission("usage:read") public Map<String,Object> usage(@ModelAttribute FilterDTO filter) { return service.statistics(filter); }
    @GetMapping("/conversations") @Permission("chat:session:read") public PageVO<Map<String,Object>> conversations(@ModelAttribute FilterDTO filter) { return service.search("conversations",filter); }
    @GetMapping("/conversations/{id}") @Permission("chat:content:read") public ConversationVO detail(@PathVariable String id) { return conversations.detail(id,true); }
    @DeleteMapping("/conversations/{id}") @Permission("chat:session:delete") public SuccessVO delete(@PathVariable String id) { return conversations.delete(id,true); }
    @GetMapping("/requests") @Permission("request:read") public PageVO<Map<String,Object>> requests(@ModelAttribute FilterDTO filter) { return service.search("requests",filter); }
    @GetMapping("/logs") @Permission("audit:read") public PageVO<Map<String,Object>> logs(@ModelAttribute FilterDTO filter) { return service.search("logs",filter); }
    @GetMapping("/online") @Permission("online:read") public Map<String,Object> online() { var rows=sessions.online();return Map.of("items",rows,"total",rows.size()); }
    @DeleteMapping("/online/{id}") @Permission("online:kick") public SuccessVO kick(@PathVariable String id) { sessions.kick(id);return new SuccessVO(); }
    @GetMapping("/services") @Permission("service:read") public Map<String,Object> services() { return service.health(); }
}
