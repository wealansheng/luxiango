package com.luxiango;

import com.luxiango.chat.ToolLogContracts;
import org.junit.jupiter.api.Test;
import tools.jackson.databind.ObjectMapper;

import static org.junit.jupiter.api.Assertions.*;

class ToolLogContractsTest {
    private final ObjectMapper json = new ObjectMapper();

    @Test void rebuildsOnlyWhitelistedFields() throws Exception {
        var node = json.readTree("{\"name\":\"plan_transit_route\",\"args\":\"{}\",\"status\":\"ok\",\"result\":\"{}\",\"error_code\":\"\",\"duration_ms\":12,\"started_at\":\"2026-01-01T00:00:00Z\",\"private\":\"secret\"}");
        var log = ToolLogContracts.toolLog(node);
        assertEquals("plan_transit_route", log.get("name"));
        assertEquals("ok", log.get("status"));
        assertEquals(12L, log.get("duration_ms"));
        assertEquals("2026-01-01T00:00:00Z", log.get("started_at"));
        assertFalse(log.containsKey("private"));
    }

    @Test void acceptsFourThousandEmojiBecauseLimitCountsCodePoints() throws Exception {
        var log = ToolLogContracts.toolLog(json.readTree("{\"name\":\"x\",\"args\":\"" + "😀".repeat(4000) + "\",\"status\":\"ok\",\"result\":\"\",\"error_code\":\"\",\"duration_ms\":1}"));
        assertEquals(4000, ((String) log.get("args")).codePointCount(0, ((String) log.get("args")).length()));
    }

    @Test void rejectsUnknownStatusOversizedPayloadAndNegativeDuration() throws Exception {
        assertThrows(IllegalArgumentException.class, () -> ToolLogContracts.toolLog(json.readTree("{\"name\":\"x\",\"args\":\"\",\"status\":\"weird\",\"result\":\"\",\"error_code\":\"\",\"duration_ms\":1}")));
        assertThrows(IllegalArgumentException.class, () -> ToolLogContracts.toolLog(json.readTree("{\"name\":\"x\",\"args\":\"" + "a".repeat(4001) + "\",\"status\":\"ok\",\"result\":\"\",\"error_code\":\"\",\"duration_ms\":1}")));
        assertThrows(IllegalArgumentException.class, () -> ToolLogContracts.toolLog(json.readTree("{\"name\":\"x\",\"args\":\"\",\"status\":\"ok\",\"result\":\"\",\"error_code\":\"\",\"duration_ms\":-1}")));
    }
}
