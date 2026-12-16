package com.luxiango.service.impl;

import com.luxiango.common.*;
import com.luxiango.config.PlatformProperties;
import com.luxiango.mapper.*;
import com.luxiango.service.*;

import jakarta.servlet.http.*;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.data.redis.core.script.DefaultRedisScript;
import org.springframework.http.ResponseCookie;
import org.springframework.stereotype.Service;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.time.Duration;
import java.util.*;

@Service
public class SessionsImpl implements Sessions {
    private final AccountMapper db;
    public final StringRedisTemplate redis;
    private final PlatformProperties config;
    private static final Duration ADMIN_TTL = Duration.ofMinutes(30), USER_TTL = Duration.ofDays(7);
    private static final DefaultRedisScript<Long> RATE = new DefaultRedisScript<>(
            "local n=redis.call('INCR',KEYS[1]); if n==1 then redis.call('EXPIRE',KEYS[1],ARGV[1]) end; return n", Long.class);
    public SessionsImpl(AccountMapper db, StringRedisTemplate redis, PlatformProperties config) { this.db = db; this.redis = redis; this.config = config; }
    public StringRedisTemplate redis() { return redis; }
    public void cookie(HttpServletResponse response, String name, String value, String realm, Duration ttl) {
        response.addHeader("Set-Cookie", ResponseCookie.from(name, value).httpOnly(true).secure(config.cookieSecure)
                .sameSite("Strict").path(SessionTokens.path(realm)).maxAge(ttl).build().toString());
    }
    public String csrf(HttpServletResponse response, String realm) {
        String token = SessionTokens.random(); cookie(response, "lx_" + realm + "_csrf", token, realm, USER_TTL); return token;
    }
    public void checkCsrf(HttpServletRequest request, String realm) {
        String expected = SessionTokens.cookie(request, "lx_" + realm + "_csrf");
        String supplied = request.getHeader("X-CSRF-Token");
        if (expected.length() != 43 || supplied == null || !MessageDigest.isEqual(expected.getBytes(StandardCharsets.UTF_8), supplied.getBytes(StandardCharsets.UTF_8)))
            throw new ApiException(403, "CSRF_INVALID", "页面验证已失效，请刷新后重试。");
    }
    public Map<String,Object> issue(HttpServletRequest request, HttpServletResponse response, String realm, String id, boolean nativeClient) {
        String table = realm.equals("admin") ? "sys_admin" : "app_user";
        var row = db.sessionAccount(realm,id);
        if (!Db.flag(row.get("enabled"))) throw ApiException.forbidden();
        String token = SessionTokens.random(), hash = SessionTokens.digest(token), key = "lx:auth:" + realm + ":" + hash;
        var value = new LinkedHashMap<String,Object>();
        value.put("id", id); value.put("realm", realm); value.put("version", row.get("auth_version"));
        value.put("native", nativeClient); value.put("created_at", java.time.Instant.now().toString()); value.put("ip", request.getRemoteAddr());
        value.put("name", row.get("display_name"));
        redis.opsForValue().set(key, db.json(value), realm.equals("admin") ? ADMIN_TTL : USER_TTL);
        String index = "lx:auth:index:" + realm + ":" + id;
        redis.opsForSet().add(index, key); redis.expire(index, USER_TTL);
        if (realm.equals("admin")) redis.opsForZSet().add("lx:auth:admins", key, System.currentTimeMillis());
        if (!nativeClient) cookie(response, "lx_" + realm, token, realm, realm.equals("admin") ? ADMIN_TTL : USER_TTL);
        db.loginTime(realm,id);
        var result = new LinkedHashMap<>(row); result.remove("auth_version"); result.remove("enabled");
        if (nativeClient) result.put("token", token);
        else result.put("csrf_token", csrf(response, realm));
        return result;
    }
    public Identity resolve(HttpServletRequest request, String realm) {
        String authorization = request.getHeader("Authorization");
        boolean bearer = authorization != null;
        String token = bearer && authorization.startsWith("Bearer ") ? authorization.substring(7) : bearer ? "" : SessionTokens.cookie(request, "lx_" + realm);
        if (!token.matches("[A-Za-z0-9_-]{43}")) return null;
        String key = "lx:auth:" + realm + ":" + SessionTokens.digest(token), encoded = redis.opsForValue().get(key);
        if (encoded == null) return null;
        var session = db.object(encoded);
        if (bearer != Db.flag(session.get("native")) || realm.equals("admin") && bearer) return null;
        String table = realm.equals("admin") ? "sys_admin" : "app_user";
        var rows = db.sessionStatus(realm,(String)session.get("id"));
        if (rows.isEmpty() || !Db.flag(rows.getFirst().get("enabled")) || ((Number)rows.getFirst().get("auth_version")).intValue() != ((Number)session.get("version")).intValue()) {
            redis.delete(key); return null;
        }
        var row = rows.getFirst();
        if (realm.equals("admin")) { redis.expire(key, ADMIN_TTL); redis.opsForZSet().add("lx:auth:admins", key, System.currentTimeMillis()); }
        return new Identity((String)session.get("id"), realm, (String)row.get("display_name"), Db.flag(row.get("must_change_password")), ((Number)row.get("auth_version")).intValue(), key);
    }
    public void revoke(String realm, String id) {
        // The DB version is the authority even when Redis cleanup is delayed or fails.
        db.revoke(realm,id);
        var keys = redis.opsForSet().members("lx:auth:index:" + realm + ":" + id);
        if (keys != null && !keys.isEmpty()) { redis.delete(keys); if (realm.equals("admin")) redis.opsForZSet().remove("lx:auth:admins", keys.toArray()); }
        redis.delete("lx:auth:index:" + realm + ":" + id);
    }
    public void logout(Identity identity, HttpServletResponse response) {
        redis.delete(identity.sessionKey());
        redis.opsForSet().remove("lx:auth:index:" + identity.realm() + ":" + identity.id(), identity.sessionKey());
        redis.opsForZSet().remove("lx:auth:admins", identity.sessionKey());
        cookie(response, "lx_" + identity.realm(), "", identity.realm(), Duration.ZERO);
    }
    public void limit(String key, int max, int seconds) {
        Long count = redis.execute(RATE, List.of("lx:rate:" + SessionTokens.digest(key)), String.valueOf(seconds));
        if (count == null || count > max) throw new ApiException(429, "RATE_LIMITED", "操作过于频繁，请稍后重试。");
    }
    public List<Map<String,Object>> online() {
        var keys = redis.opsForZSet().rangeByScore("lx:auth:admins", System.currentTimeMillis() - ADMIN_TTL.toMillis(), Double.POSITIVE_INFINITY);
        var result = new ArrayList<Map<String,Object>>();
        if (keys != null) for (String key : keys) {
            String value = redis.opsForValue().get(key);
            if (value == null) { redis.opsForZSet().remove("lx:auth:admins", key); continue; }
            var session = db.object(value);
            var rows = db.sessionStatus("admin",(String)session.get("id"));
            if (rows.isEmpty() || !Db.flag(rows.getFirst().get("enabled")) || ((Number)rows.getFirst().get("auth_version")).intValue()!=((Number)session.get("version")).intValue()) { redis.delete(key); redis.opsForZSet().remove("lx:auth:admins",key); continue; }
            result.add(Map.of("id", key.substring(key.lastIndexOf(':') + 1), "admin_id", session.get("id"), "name", session.get("name"), "ip", session.get("ip"), "created_at", session.get("created_at")));
        }
        redis.opsForZSet().removeRangeByScore("lx:auth:admins", Double.NEGATIVE_INFINITY, System.currentTimeMillis()-ADMIN_TTL.toMillis());
        return result;
    }
    public void kick(String hash) {
        if (!hash.matches("[a-f0-9]{64}")) throw ApiException.bad("会话标识无效。");
        String key="lx:auth:admin:"+hash;
        String value=redis.opsForValue().get(key);
        if(value!=null) redis.opsForSet().remove("lx:auth:index:admin:"+db.object(value).get("id"),key);
        redis.delete(key); redis.opsForZSet().remove("lx:auth:admins", key);
    }
}
