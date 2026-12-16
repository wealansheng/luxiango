package com.luxiango.service;
import jakarta.servlet.http.*;
import org.springframework.http.ResponseEntity;
import java.util.Map;
public interface QrLoginService {
    Map<String,Object> create(HttpServletRequest request,HttpServletResponse response);
    ResponseEntity<byte[]> image(String ticket,HttpServletRequest request);
    Map<String,Object> poll(Map<String,Object> body,HttpServletRequest request,HttpServletResponse response);
    Map<String,Object> discard(Map<String,Object> body,HttpServletRequest request);
    Map<String,Object> scan(Map<String,Object> body,HttpServletRequest request);
    Map<String,Object> confirm(Map<String,Object> body,HttpServletRequest request);
}
