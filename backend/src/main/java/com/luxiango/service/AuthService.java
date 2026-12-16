package com.luxiango.service;
import com.luxiango.dto.*;
import com.luxiango.vo.*;
import jakarta.servlet.http.*;
import java.util.Map;
public interface AuthService {
    Map<String,Object> csrf(HttpServletRequest request,HttpServletResponse response);
    AuthVO login(LoginDTO body,HttpServletRequest request,HttpServletResponse response);
    AuthVO register(LoginDTO body,HttpServletRequest request,HttpServletResponse response);
    AuthVO wechat(CodeDTO body,HttpServletRequest request,HttpServletResponse response);
    AuthVO me();
    SuccessVO logout(HttpServletRequest request,HttpServletResponse response);
    SuccessVO password(PasswordDTO body,HttpServletRequest request,HttpServletResponse response);
    AuthVO bind(LoginDTO body,HttpServletRequest request,HttpServletResponse response);
}
