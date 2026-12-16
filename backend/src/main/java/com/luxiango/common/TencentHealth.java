package com.luxiango.common;

import java.time.OffsetDateTime;
import java.util.*;

/** Recent real-request state only; neither credentials nor upstream error text is exposed. */
public final class TencentHealth {
    private static final Set<String> STATES=Set.of("ok","unavailable","quota_exceeded","not_checked","disabled","not_configured");
    private TencentHealth() {}
    private static String status(Object value) { return value instanceof String text && STATES.contains(text)?text:"not_checked"; }
    private static void timestamp(Map<String,Object> result,Object value) {
        if(value instanceof String text && text.length()<=40) try { OffsetDateTime.parse(text);result.put("checked_at",text); }catch(RuntimeException ignored) { }
    }
    public static Map<String,Object> sanitize(Object value,boolean reachable) {
        if(!reachable) return Map.of("status","unavailable");
        if(!(value instanceof Map<?,?> source)) return Map.of("status","not_checked");
        var result=new LinkedHashMap<String,Object>();
        for(String key:List.of("enabled","configured")) if(source.get(key) instanceof Boolean flag) result.put(key,flag);
        result.put("status",status(source.get("status")));timestamp(result,source.get("checked_at"));
        if(source.get("endpoints") instanceof Map<?,?> endpoints) {
            var clean=new LinkedHashMap<String,Object>();
            for(String name:List.of("place_search","transit")) if(endpoints.get(name) instanceof Map<?,?> endpoint) {
                var status=new LinkedHashMap<String,Object>();status.put("status",status(endpoint.get("status")));timestamp(status,endpoint.get("checked_at"));
                for(String code:List.of("provider_code","http_status")) if(endpoint.get(code) instanceof Integer n && n>=0 && n<=1000000) status.put(code,n);
                clean.put(name,status);
            }
            result.put("endpoints",clean);
        }
        return result;
    }
}
