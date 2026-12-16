package com.luxiango.common;

import jakarta.servlet.http.*;
import java.nio.charset.StandardCharsets;
import java.security.*;
import java.util.*;

public final class SessionTokens {
    private static final SecureRandom RANDOM=new SecureRandom();
    private SessionTokens() {}
    public static String random() { byte[] bytes=new byte[32]; RANDOM.nextBytes(bytes); return Base64.getUrlEncoder().withoutPadding().encodeToString(bytes); }
    public static String digest(String value) { try { return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(value.getBytes(StandardCharsets.UTF_8))); } catch(NoSuchAlgorithmException ex) { throw new IllegalStateException(ex); } }
    public static String cookie(HttpServletRequest request,String name) { if(request.getCookies()!=null) for(Cookie cookie:request.getCookies()) if(cookie.getName().equals(name)) return cookie.getValue(); return ""; }
    public static String path(String realm) { return realm.equals("admin")?"/api/admin":"/api/v1"; }
}
