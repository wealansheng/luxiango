package com.luxiango.integration;

import com.luxiango.common.*;
import com.luxiango.config.PlatformProperties;
import com.luxiango.mapper.*;
import com.luxiango.service.*;

import org.springframework.stereotype.Service;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import java.net.URI;
import java.net.URLEncoder;
import java.net.http.*;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.*;

/** Provider credentials and session_key never leave this service. */
@Service
public class Wechat {
    private static final Logger log=LoggerFactory.getLogger(Wechat.class);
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
    private synchronized String accessToken(boolean refresh) {
        ready(); String key="lx:wechat:access:"+config.wechatAppId;
        String cached=refresh?null:sessions.redis().opsForValue().get(key); if(cached!=null) return cached;
        var value=db.object(new String(send(HttpRequest.newBuilder(URI.create(config.wechatBaseUrl+"/cgi-bin/stable_token"))
                .header("Content-Type","application/json").POST(HttpRequest.BodyPublishers.ofString(db.json(Map.of("grant_type","client_credential","appid",config.wechatAppId,"secret",config.wechatAppSecret,"force_refresh",refresh))))).body(),StandardCharsets.UTF_8));
        if(!(value.get("access_token") instanceof String token) || token.isBlank()) throw providerFailure("stable_token",errorCode(value),"WECHAT_UNAVAILABLE");
        int expires=value.get("expires_in") instanceof Number n?n.intValue():7200;
        sessions.redis().opsForValue().set(key,token,Duration.ofSeconds(Math.max(1,expires-300))); return token;
    }
    public byte[] loginCode(String ticket) {
        for(int attempt=0;attempt<2;attempt++) {
            var response=send(HttpRequest.newBuilder(URI.create(config.wechatBaseUrl+"/wxa/getwxacodeunlimit?access_token="+encode(accessToken(attempt>0))))
                    .header("Content-Type","application/json").POST(HttpRequest.BodyPublishers.ofString(db.json(Map.of("scene",ticket,"page","pages/login/confirm","check_path",config.wechatCodeCheckPath,"env_version",config.wechatCodeEnv,"width",430)))));
            byte[] body=response.body();
            String type=response.headers().firstValue("content-type").orElse("");
            if(type.toLowerCase(Locale.ROOT).startsWith("image/") && body.length>0 && body.length<=1024*1024) return body;
            Integer code=null;
            if(body.length<=1024*1024) {
                try { code=errorCode(db.object(new String(body,StandardCharsets.UTF_8))); }
                catch(RuntimeException ignored) { /* Never expose an upstream body or parser exception. */ }
            }
            if(code!=null && Set.of(40001,40014,42001).contains(code)) {
                sessions.redis().delete("lx:wechat:access:"+config.wechatAppId);
                if(attempt==0) continue;
            }
            throw providerFailure("getwxacodeunlimit",code,"WECHAT_CODE_FAILED");
        }
        throw new IllegalStateException("Unreachable WeChat retry state");
    }
    private Integer errorCode(Map<String,Object> value) {
        return value.get("errcode") instanceof Number n?n.intValue():null;
    }
    private ApiException providerFailure(String operation,Integer code,String apiCode) {
        // Provider errmsg may contain credentials, IPs and request identifiers; log only the numeric code.
        log.warn("WeChat request failed: operation={}, errcode={}",operation,code==null?"unknown":code);
        String hint=code==null?"微信返回了无效响应，请稍后重试。":switch(code) {
            case 85412 -> "个人主体小程序尚未完成认证，请前往微信公众平台完成主体认证后重试。";
            case 41030 -> "小程序页面无效，请确认所选版本包含 pages/login/confirm 页面，并检查页面路径校验配置。";
            case 40013 -> "小程序 AppID 无效，请检查服务端配置。";
            case 40125 -> "小程序 AppSecret 无效，请检查服务端配置。";
            case 40164 -> "服务端出口 IP 未加入微信接口 IP 白名单，请在微信公众平台配置。";
            case 48001 -> "当前小程序没有此接口权限，请在微信公众平台检查账号资质和接口权限。";
            case 40001,40014,42001 -> "微信接口凭证失效，刷新后仍未成功，请稍后重试并检查服务端配置。";
            case 45009 -> "微信接口调用频率超限，请稍后重试。";
            case -1 -> "微信服务繁忙，请稍后重试。";
            default -> "微信接口调用失败，请根据错误码检查微信公众平台配置。";
        };
        return new ApiException(502,apiCode,hint+(code==null?"":"（微信错误码："+code+"）"));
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
