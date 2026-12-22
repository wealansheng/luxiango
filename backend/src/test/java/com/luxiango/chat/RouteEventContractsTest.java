package com.luxiango.chat;

import org.junit.jupiter.api.Test;
import tools.jackson.databind.ObjectMapper;
import com.luxiango.config.ChatProperties;
import com.luxiango.service.impl.ChatServiceImpl;
import com.luxiango.service.ConversationService;
import org.springframework.mock.web.MockHttpServletResponse;
import org.springframework.test.util.ReflectionTestUtils;
import java.io.ByteArrayInputStream;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.concurrent.Executors;
import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.ArgumentMatchers.*;
import static org.mockito.Mockito.*;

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

    private java.util.Map<String, Object> toolLog(java.util.Map<String, Object> card) {
        var value = new java.util.LinkedHashMap<String, Object>();
        for (String field : java.util.List.of("origin", "destination")) {
            var point = (java.util.Map<?, ?>) card.get(field);
            value.put(field, java.util.Map.of("name", point.get("name"), "address", point.get("address"),
                "lat", point.get("latitude"), "lng", point.get("longitude"), "coordinate_system", "gcj02"));
        }
        var plan = new java.util.LinkedHashMap<String, Object>();
        for (String field : java.util.List.of("duration_seconds", "walking_distance_meters", "transfers")) plan.put(field, card.get(field));
        plan.put("segments", ((java.util.List<?>) card.get("lines")).stream()
            .map(name -> java.util.Map.of("type", "metro", "name", name)).toList());
        value.put("plans", java.util.List.of(plan));
        value.put("preference", card.get("preference"));
        value.put("status", "ok");
        value.put("provider", "private-provider");
        return java.util.Map.of("name", "plan_transit_route", "status", "ok", "result", json.writeValueAsString(value));
    }

    @Test void legacyHistoryRecoversConnectedLegsFromVerifiedLogsAndKeepsTheSavedLatestCard() {
        var first = RouteEventContracts.route(json.readTree(route));
        var second = new java.util.LinkedHashMap<String, Object>(first);
        second.put("origin", first.get("destination"));
        second.put("destination", java.util.Map.of("name", "第三站", "address", "", "latitude", 31.3, "longitude", 121.5));
        var savedLatest = new java.util.LinkedHashMap<String, Object>(second);
        savedLatest.put("duration_seconds", 3000.0);
        var unrelated = new java.util.LinkedHashMap<String, Object>(first);
        unrelated.put("destination", second.get("destination"));
        var artifacts = new java.util.LinkedHashMap<String, Object>();
        artifacts.put("route", savedLatest);
        artifacts.put("tool_logs", java.util.List.of(toolLog(first), toolLog(second), toolLog(unrelated)));
        RouteEventContracts.restoreLegacyRoutes(artifacts, json);
        assertEquals(java.util.List.of(first, savedLatest), artifacts.get("routes"));
        assertEquals(savedLatest, artifacts.get("route"));
        RouteEventContracts.restoreLegacyRoutes(artifacts, json);
        assertEquals(java.util.List.of(first, savedLatest), artifacts.get("routes"));
    }

    @Test void legacyRecoveryIgnoresTruncatedFailedUnverifiedAndUnrelatedLogs() {
        var first = RouteEventContracts.route(json.readTree(route));
        var second = new java.util.LinkedHashMap<String, Object>(first);
        second.put("origin", first.get("destination"));
        second.put("destination", first.get("origin"));
        var firstLog = toolLog(first);
        for (var invalid : java.util.List.of(
                java.util.Map.of("name", "plan_map_route", "status", "ok", "result", "{\"status\":\"ok\",…"),
                java.util.Map.of("name", "plan_transit_route", "status", "error", "result", firstLog.get("result")),
                java.util.Map.of("name", "plan_transit_route", "status", "ok", "result", firstLog.get("result").toString().replace("gcj02", "wgs84")),
                java.util.Map.of("name", "other_tool", "status", "ok", "result", firstLog.get("result")),
                java.util.Map.of("status", "ok", "result", firstLog.get("result")))) {
            var artifacts = new java.util.LinkedHashMap<String, Object>();
            artifacts.put("route", second);
            artifacts.put("tool_logs", java.util.List.of(invalid, toolLog(second)));
            RouteEventContracts.restoreLegacyRoutes(artifacts, json);
            assertFalse(artifacts.containsKey("routes"));
            assertEquals(second, artifacts.get("route"));
        }
        var artifacts = new java.util.LinkedHashMap<String, Object>();
        artifacts.put("route", first);
        artifacts.put("tool_logs", java.util.List.of(toolLog(second), toolLog(first)));
        artifacts.put("routes", java.util.List.of(first));
        RouteEventContracts.restoreLegacyRoutes(artifacts, json);
        assertEquals(java.util.List.of(first), artifacts.get("routes"));
    }

    @Test void ownerHistoryRestoresLegacyCardsBeforeRemovingPrivateToolLogs() {
        var first = RouteEventContracts.route(json.readTree(route));
        var second = new java.util.LinkedHashMap<String, Object>(first);
        second.put("origin", first.get("destination"));
        second.put("destination", first.get("origin"));
        var saved = java.util.Map.of("route", second, "tool_logs", java.util.List.of(toolLog(first), toolLog(second)));
        var row = new java.util.LinkedHashMap<String, Object>();
        row.put("status", "complete");
        row.put("artifacts", json.writeValueAsString(saved));
        var mapper = mock(com.luxiango.mapper.ConversationMapper.class);
        when(mapper.turns("conversation")).thenReturn(java.util.List.of(row));
        when(mapper.owned("conversation", "owner", false)).thenReturn(java.util.Map.of("id", "conversation"));
        when(mapper.object(anyString())).thenAnswer(call -> json.readValue((String) call.getArgument(0),
            new tools.jackson.core.type.TypeReference<java.util.Map<String, Object>>() {}));
        var sessions = mock(com.luxiango.service.Sessions.class, RETURNS_DEEP_STUBS);
        var service = new com.luxiango.service.impl.ConversationServiceImpl(mapper, sessions, null, null, json);
        try (var access = mockStatic(com.luxiango.service.Access.class)) {
            access.when(com.luxiango.service.Access::current).thenReturn(
                new com.luxiango.common.Identity("owner", "user", "owner", false, 1, "session"));
            var detail = service.detail("conversation", false);
            var publicArtifacts = json.valueToTree(detail.turns().get(0).get("artifacts"));
            assertEquals(json.valueToTree(java.util.List.of(first, second)), publicArtifacts.get("routes"));
            assertFalse(publicArtifacts.has("tool_logs"));
            assertFalse(publicArtifacts.toString().contains("private-provider"));
        }
        verify(mapper, never()).progress(anyString(), anyString(), anyString(), anyString());
    }

    @SuppressWarnings("unchecked")
    @Test void streamedLegsAreAllWrittenToHistoryWhenTheRequestFinishes() throws Exception {
        var properties = new ChatProperties("http://unused", "fixture", 65536, 40, 8000, 16000, 1,
            Duration.ofSeconds(1), Duration.ofSeconds(1), Duration.ofSeconds(5), Duration.ofSeconds(5), Duration.ofSeconds(1));
        var records = mock(ConversationService.class);
        var first = RouteEventContracts.route(json.readTree(route));
        var second = new java.util.LinkedHashMap<String, Object>(first);
        second.put("origin", first.get("destination"));
        second.put("destination", first.get("origin"));
        var updated = new java.util.LinkedHashMap<String, Object>(first);
        updated.put("duration_seconds", 2400.0);
        try (var readers = Executors.newVirtualThreadPerTaskExecutor()) {
            var service = new ChatServiceImpl(null, json, properties, readers, records, null);
            // Exercise the same per-request state used by the Servlet, without external services.
            var constructor = Class.forName(ChatServiceImpl.class.getName() + "$StreamState").getDeclaredConstructor();
            constructor.setAccessible(true);
            var current = constructor.newInstance();
            ReflectionTestUtils.setField(current, "turn", "turn");
            ReflectionTestUtils.setField(current, "request", "request");
            ReflectionTestUtils.setField(current, "conversation", "conversation");
            var state = (ThreadLocal<Object>) ReflectionTestUtils.getField(service, "state");
            state.set(current);
            try {
                var body = new StringBuilder();
                for (var leg : java.util.List.of(first, second, updated)) {
                    body.append("event: route\ndata: ").append(json.writeValueAsString(leg)).append("\n\n");
                }
                body.append("event: answer_delta\ndata: {\"content\":\"两段路线\"}\n\nevent: done\ndata: {}\n\n");
                var response = new MockHttpServletResponse();
                ReflectionTestUtils.invokeMethod(service, "proxy",
                    new ByteArrayInputStream(body.toString().getBytes(StandardCharsets.UTF_8)), response);
                ReflectionTestUtils.invokeMethod(service, "finishRequest", false, "unused", "request");

                var artifacts = org.mockito.ArgumentCaptor.forClass(java.util.Map.class);
                verify(records).finish(eq("turn"), eq("request"), eq("两段路线"), artifacts.capture(),
                    eq("complete"), eq(""), eq(""), anyLong(), any(), eq(""));
                var saved = json.readTree(json.writeValueAsString(artifacts.getValue()));
                assertEquals(json.valueToTree(java.util.List.of(updated, second)), saved.get("routes"));
                assertEquals(json.valueToTree(updated), saved.get("route"));
                assertNull(state.get());
            } finally {
                state.remove();
            }
        }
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
