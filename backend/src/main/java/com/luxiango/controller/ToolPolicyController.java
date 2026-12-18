package com.luxiango.controller;

import com.luxiango.common.Permission;
import com.luxiango.service.ToolPolicyService;
import com.luxiango.integration.AgentClient;
import org.springframework.web.bind.annotation.*;
import java.util.*;

@RestController
@RequestMapping("/api/admin/v1/service-management")
public class ToolPolicyController {
    private final ToolPolicyService service;
    private final AgentClient agent;
    public ToolPolicyController(ToolPolicyService service, AgentClient agent) { this.service = service; this.agent = agent; }

    @GetMapping @Permission("service:manage:read")
    public Map<String,Object> read() {
        var data = service.read();
        data.put("runtime", agent.toolCatalog());
        return data;
    }

    @PutMapping @Permission("service:manage:write")
    public Map<String,Object> save(@RequestBody Map<String,Object> body) { return service.save(body); }
}
