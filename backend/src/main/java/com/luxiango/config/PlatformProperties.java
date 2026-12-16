package com.luxiango.config;


import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.stereotype.Component;

@Component
@ConfigurationProperties("luxiango.platform")
public class PlatformProperties {
    public String bootstrapUsername = "admin", bootstrapPassword = "";
    public boolean cookieSecure = true;
    public String redisNamespace = "";
    public String wechatAppId = "", wechatAppSecret = "", wechatBaseUrl = "https://api.weixin.qq.com";
    public String wechatCodeEnv = "release";
    public boolean wechatCodeCheckPath = true;
    public String chelaileBaseUrl = "http://127.0.0.1:8787", chelaileApiKey = "";
    public void setBootstrapUsername(String v) { bootstrapUsername = v; }
    public void setBootstrapPassword(String v) { bootstrapPassword = v; }
    public void setCookieSecure(boolean v) { cookieSecure = v; }
    public void setRedisNamespace(String v) { if(!v.matches("[A-Za-z0-9_:.-]{0,100}")) throw new IllegalArgumentException("Invalid Redis namespace");redisNamespace=v; }
    public void setWechatAppId(String v) { wechatAppId = v; }
    public void setWechatAppSecret(String v) { wechatAppSecret = v; }
    public void setWechatBaseUrl(String v) { wechatBaseUrl = v; }
    public void setWechatCodeEnv(String v) { if(!java.util.Set.of("release","trial","develop").contains(v)) throw new IllegalArgumentException("Invalid WeChat environment"); wechatCodeEnv=v; }
    public void setWechatCodeCheckPath(boolean v) { wechatCodeCheckPath=v; }
    public void setChelaileBaseUrl(String v) { chelaileBaseUrl = v; }
    public void setChelaileApiKey(String v) { chelaileApiKey = v; }
}
