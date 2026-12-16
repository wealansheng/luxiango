package com.luxiango.controller;
import com.luxiango.dto.ConversationDTO;
import com.luxiango.service.ConversationService;
import com.luxiango.vo.*;
import org.springframework.web.bind.annotation.*;
import java.util.Map;

@RestController
@RequestMapping("/api/v1/conversations")
public class ConversationController {
    private final ConversationService service;
    public ConversationController(ConversationService service) { this.service=service; }
    @GetMapping public PageVO<Map<String,Object>> list(@RequestParam(defaultValue="") String q,@RequestParam(defaultValue="1") int page,@RequestParam(defaultValue="20") int size) { return service.list(q,page,size); }
    @PostMapping public IdVO create(@RequestBody ConversationDTO dto) { return service.create(dto); }
    @GetMapping("/{id}") public ConversationVO detail(@PathVariable String id) { return service.detail(id,false); }
    @PutMapping("/{id}") public SuccessVO rename(@PathVariable String id,@RequestBody ConversationDTO dto) { return service.rename(id,dto); }
    @DeleteMapping("/{id}") public SuccessVO delete(@PathVariable String id) { return service.delete(id,false); }
}
