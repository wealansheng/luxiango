package com.luxiango;

import com.luxiango.common.UsageStorage;
import org.junit.jupiter.api.Test;
import java.util.Map;
import static org.junit.jupiter.api.Assertions.*;

class UsageStorageTest {
    @Test void databaseAndNamespaceMismatchCannotAppearHealthy() {
        String expected=UsageStorage.fingerprint("127.0.0.1",6379,6,"");
        for(String fingerprint:new String[]{UsageStorage.fingerprint("127.0.0.1",6379,0,""),UsageStorage.fingerprint("127.0.0.1",6379,6,"other:")})
            assertEquals("configuration_mismatch",UsageStorage.status(Map.of("status","ok","store_fingerprint",fingerprint),expected).get("status"));
        assertEquals("ok",UsageStorage.status(Map.of("status","ok","store_fingerprint",UsageStorage.fingerprint("localhost",6379,6,"")),expected).get("status"));
    }
    @Test void unavailableAndOldAgentsAreExplicitWithoutExposingConfiguration() {
        assertEquals(Map.of("status","unsupported"),UsageStorage.status(null,"expected"));
        assertEquals(Map.of("status","unavailable"),UsageStorage.status(Map.of("status","unavailable","store_fingerprint","sensitive"),"expected"));
    }
}
