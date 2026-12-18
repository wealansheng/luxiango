package com.luxiango.chat;

import org.junit.jupiter.api.Test;
import tools.jackson.databind.ObjectMapper;
import com.luxiango.config.ChatProperties;
import com.luxiango.service.impl.ChatServiceImpl;
import org.springframework.mock.web.MockHttpServletResponse;
import org.springframework.test.util.ReflectionTestUtils;
import java.io.ByteArrayInputStream;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.concurrent.Executors;
import static org.junit.jupiter.api.Assertions.*;

/** 纯内存契约测试，不启动服务或占用终端。 */
class RouteEventContractsTest {
    final ObjectMapper json = new ObjectMapper();
    final String route = """
        {"origin":{"name":"人民广场","address":"上海","latitude":31.228825,"longitude":121.474948,"private":"secret"},
         "destination":{"name":"虹桥火车站","address":"","latitude":31.193918,"longitude":121.320123},
         "preference":"less_walking","duration_seconds":1800,"walking_distance_meters":120,"transfers":0,
         "lines":["地铁2号线"],"provider":"private","key":"secret"}
        """;

    @Test void forwardsOnlyVerifiedPublicRouteFields() throws Exception {
        var result = RouteEventContracts.route(json.readTree(route));
        var output = json.writeValueAsString(result);
        assertTrue(output.contains("虹桥火车站"));
        assertFalse(output.contains("private"));
        assertFalse(output.contains("secret"));
        assertFalse(output.contains("provider"));
        assertEquals(1800.0, result.get("duration_seconds"));
    }

    @Test void historyRetainsEveryLegAndReplacesRepeatedLegWithoutChangingOrder() throws Exception {
        var first = RouteEventContracts.route(json.readTree(route));
        var second = new java.util.LinkedHashMap<String, Object>(first);
        second.put("origin", first.get("destination"));
        second.put("destination", first.get("origin"));
        var artifacts = new java.util.LinkedHashMap<String, Object>();
        RouteEventContracts.remember(artifacts, first);
        RouteEventContracts.remember(artifacts, second);
        var updated = new java.util.LinkedHashMap<String, Object>(first);
        updated.put("duration_seconds", 2400.0);
        RouteEventContracts.remember(artifacts, updated);
        assertEquals(java.util.List.of(updated, second), artifacts.get("routes"));
        assertEquals(updated, artifacts.get("route"));
        var persisted = json.readTree(json.writeValueAsString(artifacts));
        assertEquals(2, persisted.get("routes").size());
    }

    @Test void existingLegacyArtifactIsRetainedWhenAnotherLegArrives() throws Exception {
        var first = RouteEventContracts.route(json.readTree(route));
        var second = new java.util.LinkedHashMap<String, Object>(first);
        second.put("origin", first.get("destination"));
        second.put("destination", first.get("origin"));
        var artifacts = new java.util.LinkedHashMap<String, Object>();
        artifacts.put("route", first);
        RouteEventContracts.remember(artifacts, second);
        assertEquals(java.util.List.of(first, second), artifacts.get("routes"));
    }

    @Test void rejectsInvalidCoordinatesTypesUnitsAndPolicies() {
        for (String bad : new String[]{route.replace("31.228825", "100"), route.replace("121.474948", "181"),
            route.replace("1800", "0"), route.replace("1800", "\"1800\""), route.replace("less_walking", "invalid"),
            route.replace("\"transfers\":0", "\"transfers\":1.5"), route.replace("\"walking_distance_meters\":120", "\"walking_distance_meters\":-1")}) {
            assertThrows(IllegalArgumentException.class, () -> RouteEventContracts.route(json.readTree(bad)));
        }
    }

    @Test void unknownWalkingDistanceIsNotReportedAsZero() throws Exception {
        var result = RouteEventContracts.route(json.readTree(route.replace("\"walking_distance_meters\":120", "\"walking_distance_meters\":null")));
        assertTrue(result.containsKey("walking_distance_meters"));
        assertNull(result.get("walking_distance_meters"));
    }

    @Test void controllerActuallyForwardsRouteBeforeDoneAndRejectsBadRouteWithoutServers() throws Exception {
        var properties = new ChatProperties("http://unused", "fixture", 65536, 40, 8000, 16000, 1,
            Duration.ofSeconds(1), Duration.ofSeconds(1), Duration.ofSeconds(5), Duration.ofSeconds(5), Duration.ofSeconds(1));
        try (var readers = Executors.newVirtualThreadPerTaskExecutor()) {
            var controller = new ChatServiceImpl(null, json, properties, readers, null, null);
            for (boolean invalid : new boolean[]{false, true}) {
                var data = invalid ? route.replace("31.228825", "100") : route;
                var body = "event: route\ndata: " + data.replace("\n", "") + "\n\nevent: done\ndata: {}\n\n";
                var response = new MockHttpServletResponse();
                ReflectionTestUtils.invokeMethod(controller, "proxy", new ByteArrayInputStream(body.getBytes(StandardCharsets.UTF_8)), response);
                String output = response.getContentAsString(StandardCharsets.UTF_8);
                assertFalse(output.contains("secret"));
                if (invalid) {
                    assertTrue(output.contains("INVALID_STREAM"));
                    assertFalse(output.contains("event: done"));
                } else {
                    assertTrue(output.contains("event: route"));
                    assertTrue(output.contains("虹桥火车站"));
                    assertTrue(output.indexOf("event: route") < output.indexOf("event: done"));
                }
            }
        }
    }
}
