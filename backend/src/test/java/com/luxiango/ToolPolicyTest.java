package com.luxiango;

import com.luxiango.common.*;
import com.luxiango.mapper.ToolPolicyMapper;
import com.luxiango.service.impl.ToolPolicyServiceImpl;
import org.junit.jupiter.api.*;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.context.SecurityContextHolder;
import java.util.*;
import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;

class ToolPolicyTest {
    @SuppressWarnings("unchecked")
    Map<String,Object> tool(Map<String,Object> config, String name) {
        return ((List<Map<String,Object>>)config.get("tools")).stream().filter(item -> name.equals(item.get("name"))).findFirst().orElseThrow();
    }
    @AfterEach void clearIdentity() { SecurityContextHolder.clearContext(); }

    @Test void oldFiveToolConfigurationIsUpgradedWithoutLosingAdminSettings() {
        var old = ToolPolicy.defaults();
        @SuppressWarnings("unchecked") var all = (List<Map<String,Object>>) old.get("tools");
        old.put("tools",new ArrayList<>(all.subList(0,5)));
        tool(old,"plan_transit_route").put("enabled",false);
        tool(old,"plan_transit_route").put("prompt","管理员自定义");
        tool(old,"plan_transit_route").put("priority",999);
        old.put("planning_prompt","规划规则");
        var upgraded = ToolPolicy.upgrade(old);
        assertEquals(false,tool(upgraded,"plan_transit_route").get("enabled"));
        assertEquals("管理员自定义",tool(upgraded,"plan_transit_route").get("prompt"));
        assertEquals(999,tool(upgraded,"plan_transit_route").get("priority"));
        assertEquals("规划规则",upgraded.get("planning_prompt"));
        assertEquals(8,((List<?>)upgraded.get("tools")).size());
        assertDoesNotThrow(() -> ToolPolicy.validate(upgraded));
        assertEquals(5,((List<?>)old.get("tools")).size());
    }

    @Test void allToolsAreRequiredAndInteractionAndSearchDependenciesAreProtected() {
        assertDoesNotThrow(() -> ToolPolicy.validate(ToolPolicy.defaults()));
        var config = ToolPolicy.defaults(); tool(config,"request_human_input").put("enabled",false);
        assertThrows(ApiException.class, () -> ToolPolicy.validate(config));
        var dependent = ToolPolicy.defaults(); tool(dependent,"list_cities").put("enabled",false);
        assertThrows(ApiException.class, () -> ToolPolicy.validate(dependent));
        tool(dependent,"search_transit").put("enabled",false);
        assertDoesNotThrow(() -> ToolPolicy.validate(dependent));
        var duplicate = ToolPolicy.defaults(); tool(duplicate,"plan_map_route").put("priority",10);
        assertThrows(ApiException.class, () -> ToolPolicy.validate(duplicate));
        var decimal = ToolPolicy.defaults(); tool(decimal,"plan_map_route").put("priority",20.0);
        assertThrows(ApiException.class, () -> ToolPolicy.validate(decimal));
        var unknown = ToolPolicy.defaults(); tool(unknown,"plan_map_route").put("name","shell");
        assertThrows(ApiException.class, () -> ToolPolicy.validate(unknown));
        var longPrompt = ToolPolicy.defaults(); longPrompt.put("planning_prompt","x".repeat(8001));
        assertThrows(ApiException.class, () -> ToolPolicy.validate(longPrompt));
    }

    @Test void concurrentSaveFailsInsteadOfOverwritingAndInvalidConfigNeverReachesStorage() {
        var mapper = mock(ToolPolicyMapper.class); var service = new ToolPolicyServiceImpl(mapper);
        SecurityContextHolder.getContext().setAuthentication(new UsernamePasswordAuthenticationToken(
                new Identity("admin","admin","管理员",false,0,"fixture"),null,List.of()));
        when(mapper.save(anyMap(),eq("管理员"),eq(3L))).thenReturn(0);
        var conflict = assertThrows(ApiException.class, () -> service.save(Map.of("revision",3,"config",ToolPolicy.defaults())));
        assertEquals(409,conflict.status); assertEquals("CONFIG_CONFLICT",conflict.code);
        verify(mapper).save(anyMap(),eq("管理员"),eq(3L));
        clearInvocations(mapper);
        var invalid = ToolPolicy.defaults(); tool(invalid,"request_human_input").put("enabled",false);
        assertThrows(ApiException.class, () -> service.save(Map.of("revision",3,"config",invalid)));
        verifyNoInteractions(mapper);
    }
}
