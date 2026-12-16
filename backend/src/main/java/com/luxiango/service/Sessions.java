package com.luxiango.service;

import com.luxiango.common.Identity;
import jakarta.servlet.http.*;
import org.springframework.data.redis.core.StringRedisTemplate;
import java.time.Duration;
import java.util.*;

public interface Sessions {
    StringRedisTemplate redis();
    void cookie(HttpServletResponse response,String name,String value,String realm,Duration ttl);
    String csrf(HttpServletResponse response,String realm);
    void checkCsrf(HttpServletRequest request,String realm);
    Map<String,Object> issue(HttpServletRequest request,HttpServletResponse response,String realm,String id,boolean nativeClient);
    Identity resolve(HttpServletRequest request,String realm);
    void revoke(String realm,String id);
    void logout(Identity identity,HttpServletResponse response);
    void limit(String key,int max,int seconds);
    List<Map<String,Object>> online();
    void kick(String hash);
}
