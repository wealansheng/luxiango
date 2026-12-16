package com.luxiango.service.impl;
import org.springframework.stereotype.Service;

import com.luxiango.common.*;
import com.luxiango.mapper.*;
import com.luxiango.service.*;
import com.luxiango.integration.Wechat;

import jakarta.servlet.http.*;
import org.springframework.data.redis.core.script.DefaultRedisScript;
import org.springframework.http.*;
import org.springframework.web.bind.annotation.*;
import java.time.*;
import java.util.*;

/** Browser-bound tickets are confirmed by an authenticated miniapp, never by an OpenID supplied by the client. */
@Service
public class QrLoginServiceImpl implements QrLoginService {
    private static final Duration TTL=Duration.ofMinutes(3);
    private final Sessions sessions; private final Db db; private final Wechat wechat; private final Audit audit;
    private static final DefaultRedisScript<String> TRANSITION=new DefaultRedisScript<>("""
        local raw=redis.call('GET',KEYS[1]); if not raw then return 'expired' end
        local v=cjson.decode(raw)
        if ARGV[1]=='poll' then
          if v.browser~=ARGV[2] then return 'forbidden' end
          if v.state=='confirmed' then
            local uid=v.user_id; v.state='consumed'; redis.call('PSETEX',KEYS[1],math.max(1,redis.call('PTTL',KEYS[1])),cjson.encode(v)); return 'user:'..uid
          end
          return v.state
        end
        if ARGV[1]=='discard' then
          if v.browser~=ARGV[2] then return 'forbidden' end
          v.state='cancelled'; redis.call('PSETEX',KEYS[1],math.max(1,redis.call('PTTL',KEYS[1])),cjson.encode(v)); return v.state
        end
        if v.state~='pending' and v.state~='scanned' then return v.state end
        if v.user_id and v.user_id~=ARGV[2] then return 'forbidden' end
        v.user_id=ARGV[2]
        if ARGV[1]=='scan' then v.state='scanned'
        elseif ARGV[1]=='confirm' then v.state='confirmed'
        elseif ARGV[1]=='cancel' then v.state='cancelled' end
        redis.call('PSETEX',KEYS[1],math.max(1,redis.call('PTTL',KEYS[1])),cjson.encode(v)); return v.state
        """,String.class);
    public QrLoginServiceImpl(Sessions sessions,Db db,Wechat wechat,Audit audit) { this.sessions=sessions; this.db=db; this.wechat=wechat; this.audit=audit; }
    private String key(String ticket) { if(ticket==null || !ticket.matches("[A-Za-z0-9_-]{32}")) throw ApiException.bad("登录码无效。"); return "lx:qr:"+ticket; }
    private String proof(HttpServletRequest request) {
        String value=SessionTokens.cookie(request,"lx_login_browser");
        if(!value.matches("[A-Za-z0-9_-]{43}")) throw ApiException.forbidden();
        return SessionTokens.digest(value);
    }
    public Map<String,Object> create(HttpServletRequest request,HttpServletResponse response) {
        sessions.limit("qr-create:"+request.getRemoteAddr(),10,600);
        String browser=SessionTokens.cookie(request,"lx_login_browser");
        if(!browser.matches("[A-Za-z0-9_-]{43}")) { browser=SessionTokens.random(); sessions.cookie(response,"lx_login_browser",browser,"user",Duration.ofDays(1)); }
        String ticket=SessionTokens.random().substring(0,32), key=key(ticket);
        byte[] image=wechat.loginCode(ticket);
        String agent=Optional.ofNullable(request.getHeader("User-Agent")).orElse("网页浏览器");
        sessions.redis().opsForValue().set(key,db.json(Map.of("browser",SessionTokens.digest(browser),"state","pending","created_at",Instant.now().toString(),"device",agent.substring(0,Math.min(100,agent.length())))),TTL);
        sessions.redis().opsForValue().set(key+":image",Base64.getEncoder().encodeToString(image),TTL);
        return Map.of("ticket",ticket,"expires_in",TTL.toSeconds(),"image_url","/api/v1/auth/qr/"+ticket+"/image");
    }
    public ResponseEntity<byte[]> image(String ticket,HttpServletRequest request) {
        String key=key(ticket), value=sessions.redis().opsForValue().get(key);
        if(value==null) throw new ApiException(410,"QR_EXPIRED","登录码已过期。");
        if(!proof(request).equals(db.object(value).get("browser"))) throw ApiException.forbidden();
        String image=sessions.redis().opsForValue().get(key+":image");
        if(image==null) throw new ApiException(410,"QR_EXPIRED","登录码已过期。");
        return ResponseEntity.ok().contentType(MediaType.IMAGE_PNG).cacheControl(CacheControl.noStore()).body(Base64.getDecoder().decode(image));
    }
    public Map<String,Object> poll(Map<String,Object> body,HttpServletRequest request,HttpServletResponse response) {
        sessions.limit("qr-poll:"+proof(request),120,60);
        String ticket=Db.text(body,"ticket",32,32);
        String state=sessions.redis().execute(TRANSITION,List.of(key(ticket)),"poll",proof(request));
        if("forbidden".equals(state)) throw ApiException.forbidden();
        if(state!=null && state.startsWith("user:")) {
            String id=state.substring(5);
            var account=sessions.issue(request,response,"user",id,false);
            audit.record(request,"login","user",id,(String)account.get("display_name"),"qr_login",id,true);
            return Map.of("state","confirmed","user",account);
        }
        return Map.of("state",state==null?"expired":state);
    }
    public Map<String,Object> discard(Map<String,Object> body,HttpServletRequest request) {
        String state=sessions.redis().execute(TRANSITION,List.of(key(Db.text(body,"ticket",32,32))),"discard",proof(request));
        if("forbidden".equals(state)) throw ApiException.forbidden();
        return Map.of("state",state==null?"expired":state);
    }
    private Identity miniapp(HttpServletRequest request) {
        Identity identity=Access.current(); if(!identity.realm().equals("user") || request.getHeader("Authorization")==null) throw ApiException.forbidden(); return identity;
    }
    public Map<String,Object> scan(Map<String,Object> body,HttpServletRequest request) {
        Identity identity=miniapp(request); String key=key(Db.text(body,"ticket",32,32));
        String state=sessions.redis().execute(TRANSITION,List.of(key),"scan",identity.id());
        if(!"scanned".equals(state)) throw new ApiException(409,"QR_UNAVAILABLE","登录码已失效或已被其他用户扫描，请刷新网站登录码。");
        var record=db.object(Objects.requireNonNull(sessions.redis().opsForValue().get(key)));
        return Map.of("state",state,"device",record.get("device"),"created_at",record.get("created_at"),"expires_in",Math.max(0,sessions.redis().getExpire(key)));
    }
    public Map<String,Object> confirm(Map<String,Object> body,HttpServletRequest request) {
        Identity identity=miniapp(request); String ticket=Db.text(body,"ticket",32,32);
        boolean confirm=request.getRequestURI().endsWith("/confirm");
        String state=sessions.redis().execute(TRANSITION,List.of(key(ticket)),confirm?"confirm":"cancel",identity.id());
        String expected=confirm?"confirmed":"cancelled";
        if(!expected.equals(state)) throw new ApiException(409,"QR_UNAVAILABLE","登录码已失效，请刷新网站登录码。");
        audit.record(request,"login","user",identity.id(),identity.name(),confirm?"qr_confirm":"qr_cancel",SessionTokens.digest(ticket).substring(0,16),true);
        return Map.of("state",state);
    }
}
