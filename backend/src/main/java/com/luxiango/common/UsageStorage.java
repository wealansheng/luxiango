package com.luxiango.common;

import java.util.Locale;
import java.util.Map;

/** Shared with the Agent health contract; credentials are never part of the fingerprint. */
public final class UsageStorage {
    private UsageStorage() {}
    public static String fingerprint(String host,int port,int database,String namespace) {
        host=host.strip().toLowerCase(Locale.ROOT);
        if(host.equals("localhost") || host.equals("::1") || host.equals("[::1]")) host="127.0.0.1";
        return SessionTokens.digest(host+"|"+port+"|"+database+"|"+namespace);
    }
    public static Map<String,Object> status(Object reporting,String expected) {
        if(!(reporting instanceof Map<?,?> report)) return Map.of("status","unsupported");
        if(!"ok".equals(report.get("status"))) return Map.of("status","unavailable");
        return Map.of("status",expected.equals(report.get("store_fingerprint"))?"ok":"configuration_mismatch");
    }
}
