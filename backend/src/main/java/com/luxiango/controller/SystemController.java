package com.luxiango.controller;
import com.luxiango.common.Permission;
import com.luxiango.dto.SystemDTO;
import com.luxiango.service.SystemService;
import com.luxiango.vo.*;
import org.springframework.web.bind.annotation.*;
import java.util.Map;

@RestController
@RequestMapping("/api/admin/v1")
public class SystemController {
    private final SystemService service;
    public SystemController(SystemService service) { this.service=service; }
    @GetMapping("/{resource:admins|roles|permissions|users|dictionaries}") @Permission("$system")
    public PageVO<Map<String,Object>> list(@PathVariable String resource,@RequestParam(defaultValue="") String q,@RequestParam(defaultValue="1") int page,@RequestParam(defaultValue="20") int size) { return service.list(resource,q,page,size,null); }
    @PostMapping("/{resource:admins|roles|permissions|dictionaries}") @Permission("$system")
    public IdVO create(@PathVariable String resource,@RequestBody SystemDTO dto) { return service.save(resource,null,dto,null); }
    @PutMapping("/{resource:admins|roles|permissions|users|dictionaries}/{id}") @Permission("$system")
    public IdVO update(@PathVariable String resource,@PathVariable String id,@RequestBody SystemDTO dto) { return service.save(resource,id,dto,null); }
    @DeleteMapping("/{resource:admins|roles|permissions|dictionaries}/{id}") @Permission("$system")
    public SuccessVO delete(@PathVariable String resource,@PathVariable String id) { return service.delete(resource,id,null); }
    @PostMapping("/{resource:admins|users}/{id}/password") @Permission("$system")
    public SuccessVO password(@PathVariable String resource,@PathVariable String id,@RequestBody SystemDTO dto) { return service.reset(resource,id,dto.password()); }
    @GetMapping("/dictionaries/{dictionary}/items") @Permission("sys:dict:read")
    public PageVO<Map<String,Object>> items(@PathVariable String dictionary,@RequestParam(defaultValue="1") int page,@RequestParam(defaultValue="20") int size) { return service.list("items","",page,size,dictionary); }
    @PostMapping("/dictionaries/{dictionary}/items") @Permission("sys:dict:write")
    public IdVO createItem(@PathVariable String dictionary,@RequestBody SystemDTO dto) { return service.save("items",null,dto,dictionary); }
    @PutMapping("/dictionaries/{dictionary}/items/{id}") @Permission("sys:dict:write")
    public IdVO updateItem(@PathVariable String dictionary,@PathVariable String id,@RequestBody SystemDTO dto) { return service.save("items",id,dto,dictionary); }
    @DeleteMapping("/dictionaries/{dictionary}/items/{id}") @Permission("sys:dict:write")
    public SuccessVO deleteItem(@PathVariable String dictionary,@PathVariable String id) { return service.delete("items",id,dictionary); }
}
