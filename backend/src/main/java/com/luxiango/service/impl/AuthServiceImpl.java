package com.luxiango.service.impl;
import com.luxiango.dto.*;
import com.luxiango.vo.*;
import org.springframework.stereotype.Service;

import com.luxiango.common.*;
import com.luxiango.service.*;
import com.luxiango.integration.Wechat;

import jakarta.servlet.http.*;
import org.springframework.web.bind.annotation.*;
import java.util.*;

@Service
public class AuthServiceImpl implements AuthService {
    private final Accounts accounts; private final Sessions sessions; private final Audit audit; private final Wechat wechat;
    public AuthServiceImpl(Accounts accounts,Sessions sessions,Audit audit,Wechat wechat) { this.accounts=accounts; this.sessions=sessions; this.audit=audit; this.wechat=wechat; }
    private String realm(HttpServletRequest request) { return request.getRequestURI().startsWith("/api/admin/")?"admin":"user"; }
    public Map<String,Object> csrf(HttpServletRequest request,HttpServletResponse response) { return Map.of("csrf_token",sessions.csrf(response,realm(request)),"wechat_enabled",wechat.configured()); }
    public AuthVO login(LoginDTO body,HttpServletRequest request,HttpServletResponse response) {
        String realm=realm(request), name=Credentials.username(body.username()), secret=Credentials.password(body.password());
        sessions.limit("login:ip:"+realm+":"+request.getRemoteAddr(),30,600); sessions.limit("login:account:"+realm+":"+name.toLowerCase(Locale.ROOT),10,600);
        try {
            String id=accounts.authenticate(realm,name,secret);
            var result=sessions.issue(request,response,realm,id,false);
            audit.record(request,"login",realm,id,name,"password_login",id,true); return AuthVO.from(result);
        } catch(ApiException ex) { audit.record(request,"login",realm,null,name,"password_login","",false); throw ex; }
    }
    public AuthVO register(LoginDTO body,HttpServletRequest request,HttpServletResponse response) {
        sessions.limit("register:"+request.getRemoteAddr(),5,3600);
        String id=accounts.register(body.username(),body.password());
        var result=sessions.issue(request,response,"user",id,false);
        audit.record(request,"login","user",id,(String)result.get("username"),"register",id,true); return AuthVO.from(result);
    }
    public AuthVO wechat(CodeDTO body,HttpServletRequest request,HttpServletResponse response) {
        if(!"miniapp".equals(request.getHeader("X-Client-Type"))) throw ApiException.bad("请使用微信小程序登录。");
        sessions.limit("wechat:"+request.getRemoteAddr(),30,600);
        try {
            String id=accounts.wechat(wechat.openId(body.code()));
            var result=sessions.issue(request,response,"user",id,true);
            audit.record(request,"login","user",id,(String)result.get("display_name"),"wechat_login",id,true); return AuthVO.from(result);
        } catch(ApiException ex) { audit.record(request,"login","user",null,"","wechat_login","",false); throw ex; }
    }
    public AuthVO me() { return AuthVO.from(accounts.profile(Access.current())); }
    public SuccessVO logout(HttpServletRequest request,HttpServletResponse response) {
        Identity identity=Access.current(); sessions.logout(identity,response); audit.record(request,"login",identity.realm(),identity.id(),identity.name(),"logout",identity.id(),true); return new SuccessVO();
    }
    public SuccessVO password(PasswordDTO body,HttpServletRequest request,HttpServletResponse response) {
        Identity identity=Access.current(); accounts.changePassword(identity,body.old_password(),body.new_password());
        sessions.logout(identity,response); audit.record(request,"operation",identity.realm(),identity.id(),identity.name(),"change_password",identity.id(),true); return new SuccessVO();
    }
    public AuthVO bind(LoginDTO body,HttpServletRequest request,HttpServletResponse response) {
        Identity identity=Access.current();
        if(request.getHeader("Authorization")==null) throw ApiException.forbidden();
        sessions.limit("bind:"+identity.id(),5,600);
        String id=accounts.bind(identity,body.username(),body.password());
        var result=sessions.issue(request,response,"user",id,true); audit.record(request,"operation","user",identity.id(),identity.name(),"bind_account",id,true); return AuthVO.from(result);
    }
}
