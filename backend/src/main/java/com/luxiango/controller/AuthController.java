package com.luxiango.controller;
import com.luxiango.dto.*;
import com.luxiango.vo.*;
import com.luxiango.service.AuthService;
import jakarta.servlet.http.*;
import org.springframework.web.bind.annotation.*;
import java.util.Map;

@RestController
public class AuthController {
    private final AuthService auth;
    public AuthController(AuthService auth) { this.auth=auth; }
    @GetMapping({"/api/admin/v1/auth/csrf","/api/v1/auth/csrf"}) public Map<String,Object> csrf(HttpServletRequest req,HttpServletResponse res) { return auth.csrf(req,res); }
    @PostMapping({"/api/admin/v1/auth/login","/api/v1/auth/login"}) public AuthVO login(@RequestBody LoginDTO dto,HttpServletRequest req,HttpServletResponse res) { return auth.login(dto,req,res); }
    @PostMapping("/api/v1/auth/register") public AuthVO register(@RequestBody LoginDTO dto,HttpServletRequest req,HttpServletResponse res) { return auth.register(dto,req,res); }
    @PostMapping("/api/v1/auth/wechat") public AuthVO wechat(@RequestBody CodeDTO dto,HttpServletRequest req,HttpServletResponse res) { return auth.wechat(dto,req,res); }
    @GetMapping({"/api/admin/v1/auth/me","/api/v1/auth/me"}) public AuthVO me() { return auth.me(); }
    @PostMapping({"/api/admin/v1/auth/logout","/api/v1/auth/logout"}) public SuccessVO logout(HttpServletRequest req,HttpServletResponse res) { return auth.logout(req,res); }
    @PostMapping({"/api/admin/v1/auth/password","/api/v1/auth/password"}) public SuccessVO password(@RequestBody PasswordDTO dto,HttpServletRequest req,HttpServletResponse res) { return auth.password(dto,req,res); }
    @PostMapping("/api/v1/auth/bind") public AuthVO bind(@RequestBody LoginDTO dto,HttpServletRequest req,HttpServletResponse res) { return auth.bind(dto,req,res); }
}
