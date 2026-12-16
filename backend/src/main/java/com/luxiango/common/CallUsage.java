package com.luxiango.common;

import java.math.BigInteger;
import java.util.*;

/** New counters are reported together; legacy snapshots preserve unknown values as NULL. */
public record CallUsage(Long modelCalls,Long toolCalls,Map<String,Long> toolCounts,Long tencentCalls,Map<String,Long> tencentCounts) {
    private static final Set<String> FIELDS=Set.of("model_calls","tool_calls","tool_counts","tencent_api_calls","tencent_api_counts");
    private static long count(Object value) {
        if(!(value instanceof Byte || value instanceof Short || value instanceof Integer || value instanceof Long || value instanceof BigInteger)) throw new IllegalArgumentException("Invalid call count");
        BigInteger number=new BigInteger(value.toString());
        if(number.signum()<0 || number.compareTo(BigInteger.valueOf(Long.MAX_VALUE))>0) throw new IllegalArgumentException("Invalid call count");
        return number.longValue();
    }
    private static Map<String,Long> counts(Object value,boolean tencent,long expected) {
        if(!(value instanceof Map<?,?> rows) || rows.size()>100) throw new IllegalArgumentException("Invalid call breakdown");
        var result=new LinkedHashMap<String,Long>();long total=0;
        for(var entry:rows.entrySet()) {
            if(!(entry.getKey() instanceof String key) || !key.matches("[a-zA-Z][a-zA-Z0-9_]{0,99}") || tencent && !Set.of("place_search","transit").contains(key)) throw new IllegalArgumentException("Invalid call name");
            long calls=count(entry.getValue());
            try { total=Math.addExact(total,calls); } catch(ArithmeticException invalid) { throw new IllegalArgumentException("Invalid call total"); }
            result.put(key,calls);
        }
        if(total!=expected) throw new IllegalArgumentException("Inconsistent call total");
        return result;
    }
    public static CallUsage from(Map<String,Object> report) {
        if(FIELDS.stream().noneMatch(report::containsKey)) return new CallUsage(null,null,null,null,null);
        long models=count(report.get("model_calls")),tools=count(report.get("tool_calls")),maps=count(report.get("tencent_api_calls"));
        return new CallUsage(models,tools,counts(report.get("tool_counts"),false,tools),maps,counts(report.get("tencent_api_counts"),true,maps));
    }
}
