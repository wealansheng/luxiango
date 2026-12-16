package com.luxiango.common;

import java.nio.charset.StandardCharsets;
import java.util.Locale;

public final class Credentials {
    private Credentials() {}
    public static String username(String input) { if(input==null || !input.matches("[A-Za-z][A-Za-z0-9_]{3,31}")) throw ApiException.bad("用户名须以字母开头，由 4–32 位字母、数字或下划线组成。"); return input.toLowerCase(Locale.ROOT); }
    public static String password(String value) { if(value==null || value.length()<8 || value.getBytes(StandardCharsets.UTF_8).length>72 || value.isBlank()) throw ApiException.bad("密码至少 8 个字符，UTF-8 长度不超过 72 字节。"); return value; }
}
