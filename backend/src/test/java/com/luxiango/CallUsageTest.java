package com.luxiango;

import com.luxiango.common.*;
import org.junit.jupiter.api.Test;
import java.util.*;
import static org.junit.jupiter.api.Assertions.*;

class CallUsageTest {
    private Map<String,Object> valid() { return new LinkedHashMap<>(Map.of("model_calls",3,"tool_calls",2,"tool_counts",Map.of("plan_transit_route",2),"tencent_api_calls",3,"tencent_api_counts",Map.of("place_search",2,"transit",1))); }
    @Test void legacyCountsStayUnknownAndNewCountsAreStrict() {
        assertNull(CallUsage.from(Map.of("total_token",4)).toolCalls());
        assertEquals(3L,CallUsage.from(valid()).tencentCalls());
        for(Object value:List.of(-1,1.0,true,"1")) { var report=valid();report.put("model_calls",value);assertThrows(IllegalArgumentException.class,()->CallUsage.from(report)); }
        var mismatch=valid();mismatch.put("tool_calls",3);assertThrows(IllegalArgumentException.class,()->CallUsage.from(mismatch));
        var missing=valid();missing.remove("tool_counts");assertThrows(IllegalArgumentException.class,()->CallUsage.from(missing));
        var overflow=valid();overflow.put("tool_counts",Map.of("one",Long.MAX_VALUE,"two",1));assertThrows(IllegalArgumentException.class,()->CallUsage.from(overflow));
    }
    @Test void tencentHealthIsIndependentAndSanitized() {
        assertEquals(Map.of("status","unavailable"),TencentHealth.sanitize(Map.of("status","ok","configured",true),false));
        assertEquals("not_checked",TencentHealth.sanitize(Map.of("configured",true),true).get("status"));
        var value=TencentHealth.sanitize(Map.of("status","quota_exceeded","enabled",true,"configured",true,"key","secret","endpoints",Map.of("transit",Map.of("status","quota_exceeded","provider_code",121,"http_status",200,"message","secret"))),true);
        assertEquals("quota_exceeded",value.get("status"));assertFalse(value.toString().contains("secret"));
        assertEquals(121,((Map<?,?>)((Map<?,?>)value.get("endpoints")).get("transit")).get("provider_code"));
    }
}
