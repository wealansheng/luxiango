package com.luxiango.integration;

import com.luxiango.common.*;
import com.luxiango.config.PlatformProperties;
import com.luxiango.mapper.*;
import com.luxiango.service.*;

import org.springframework.stereotype.Service;
import java.net.URI;
import java.net.URLEncoder;
import java.net.http.*;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.*;

/** Provider credentials and session_key never leave this service. */
@Service
public class Wechat {
    private final PlatformProperties config; private final Db db; private final Sessions sessions;
    private final HttpClient client=HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(3)).build();
    public Wechat(PlatformProperties config,Db db,Sessions sessions) { this.config=config; this.db=db; this.sessions=sessions; }
    public boolean configured() { return !config.wechatAppId.isBlank() && !config.wechatAppSecret.isBlank(); }
    private void ready() { if(!configured()) throw new ApiException(503,"WECHAT_NOT_CONFIGURED","微信登录尚未配置。"); }
    private String encode(String value) { return URLEncoder.encode(value,StandardCharsets.UTF_8); }
    public String openId(String code) {
        ready();
        if(code==null || code.isBlank() || code.length()>256) throw ApiException.bad("微信登录凭证无效。");
        var value=db.object(new String(send(HttpRequest.newBuilder(URI.create(config.wechatBaseUrl+"/sns/jscode2session?appid="+encode(config.wechatAppId)+"&secret="+encode(config.wechatAppSecret)+"&js_code="+encode(code)+"&grant_type=authorization_code")).GET()).body(),StandardCharsets.UTF_8));
        if(!(value.get("openid") instanceof String openId) || openId.isBlank() || openId.length()>128) throw new ApiException(401,"WECHAT_LOGIN_FAILED","微信登录凭证无效，请重新登录。");
        return openId;
    }
    private synchronized String accessToken() {
        ready(); String key="lx:wechat:access:"+config.wechatAppId;
        String cached=sessions.redis().opsForValue().get(key); if(cached!=null) return cached;
        var value=db.object(new String(send(HttpRequest.newBuilder(URI.create(config.wechatBaseUrl+"/cgi-bin/stable_token"))
                .header("Content-Type","application/json").POST(HttpRequest.BodyPublishers.ofString(db.json(Map.of("grant_type","client_credential","appid",config.wechatAppId,"secret",config.wechatAppSecret,"force_refresh",false))))).body(),StandardCharsets.UTF_8));
        if(!(value.get("access_token") instanceof String token)) throw new ApiException(502,"WECHAT_UNAVAILABLE","微信服务暂时不可用。");
        int expires=value.get("expires_in") instanceof Number n?n.intValue():7200;
        sessions.redis().opsForValue().set(key,token,Duration.ofSeconds(Math.max(1,expires-300))); return token;
    }
    public byte[] loginCode(String ticket) {
        var response=send(HttpRequest.newBuilder(URI.create(config.wechatBaseUrl+"/wxa/getwxacodeunlimit?access_token="+encode(accessToken())))
                .header("Content-Type","application/json").POST(HttpRequest.BodyPublishers.ofString(db.json(Map.of("scene",ticket,"page","pages/login/confirm","check_path",config.wechatCodeCheckPath,"env_version",config.wechatCodeEnv,"width",430)))));
        byte[] body=response.body();
        String type=response.headers().firstValue("content-type").orElse("");
        if(!type.startsWith("image/") || body.length>1024*1024) {
            sessions.redis().delete("lx:wechat:access:"+config.wechatAppId);
            throw new ApiException(502,"WECHAT_CODE_FAILED","小程序码生成失败，请检查小程序发布状态和服务端配置。");
        }
        return body;
    }
    private HttpResponse<byte[]> send(HttpRequest.Builder builder) {
        try {
            var response=client.send(builder.timeout(Duration.ofSeconds(8)).build(),HttpResponse.BodyHandlers.ofByteArray());
            if(response.statusCode()!=200) throw new ApiException(502,"WECHAT_UNAVAILABLE","微信服务暂时不可用。");
            return response;
        } catch(InterruptedException ex) { Thread.currentThread().interrupt(); throw new ApiException(502,"WECHAT_UNAVAILABLE","微信服务请求已中断。"); }
        catch(java.io.IOException ex) { throw new ApiException(502,"WECHAT_UNAVAILABLE","微信服务暂时不可用。"); }
    }
}
