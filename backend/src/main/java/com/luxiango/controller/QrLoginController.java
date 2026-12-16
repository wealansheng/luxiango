package com.luxiango.controller;
import com.luxiango.dto.TicketDTO;
import com.luxiango.service.QrLoginService;
import com.luxiango.common.ApiException;
import jakarta.servlet.http.*;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;
import java.util.Map;

@RestController
@RequestMapping("/api/v1/auth/qr")
public class QrLoginController {
    private final QrLoginService service;
    public QrLoginController(QrLoginService service) { this.service=service; }
    private Map<String,Object> body(TicketDTO dto) { if(dto.ticket()==null) throw ApiException.bad("登录码无效。"); return Map.of("ticket",dto.ticket()); }
    @PostMapping public Map<String,Object> create(HttpServletRequest req,HttpServletResponse res) { return service.create(req,res); }
    @GetMapping("/{ticket}/image") public ResponseEntity<byte[]> image(@PathVariable String ticket,HttpServletRequest req) { return service.image(ticket,req); }
    @PostMapping("/poll") public Map<String,Object> poll(@RequestBody TicketDTO dto,HttpServletRequest req,HttpServletResponse res) { return service.poll(body(dto),req,res); }
    @PostMapping("/discard") public Map<String,Object> discard(@RequestBody TicketDTO dto,HttpServletRequest req) { return service.discard(body(dto),req); }
    @PostMapping("/scan") public Map<String,Object> scan(@RequestBody TicketDTO dto,HttpServletRequest req) { return service.scan(body(dto),req); }
    @PostMapping({"/confirm","/cancel"}) public Map<String,Object> confirm(@RequestBody TicketDTO dto,HttpServletRequest req) { return service.confirm(body(dto),req); }
}
