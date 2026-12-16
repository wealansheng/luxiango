package com.luxiango;

import com.luxiango.common.*;
import com.luxiango.mapper.SystemMapper;
import com.luxiango.service.*;
import com.luxiango.service.impl.SystemServiceImpl;
import com.luxiango.dto.SystemDTO;
import org.junit.jupiter.api.Test;
import org.springframework.security.crypto.password.PasswordEncoder;
import tools.jackson.databind.ObjectMapper;
import java.util.*;
import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.ArgumentMatchers.*;
import static org.mockito.Mockito.*;

class MenuHierarchyTest {
    private static Map<String,Object> node(String id,String kind,String parent,boolean enabled) { return Map.of("id",id,"kind",kind,"parent_id",parent,"enabled",enabled); }
    private static List<String> ids(List<Map<String,Object>> rows) { return rows.stream().map(row->(String)row.get("id")).toList(); }

    @Test void authorizedPagesBringTheirAncestorsWithoutGrantingSiblings() {
        var rows=List.of(node("root","directory","",true),node("nested","directory","root",true),node("allowed","menu","nested",true),node("denied","menu","root",true),node("empty","directory","",true));
        assertEquals(List.of("root","nested","allowed"),ids(PermissionTree.menus(rows,Set.of("allowed"),false)));
        assertEquals(List.of(),ids(PermissionTree.menus(rows,Set.of("root"),false)));
        assertEquals(List.of("root","nested","allowed","denied"),ids(PermissionTree.menus(rows,Set.of(),true)));
    }

    @Test void disabledMissingOrCyclicParentsDenyPagesAndButtons() {
        for(var rows:List.of(
            List.of(node("root","directory","",false),node("page","menu","root",true),node("button","button","page",true)),
            List.of(node("page","menu","missing",true),node("button","button","page",true)),
            List.of(node("root","directory","nested",true),node("nested","directory","root",true),node("page","menu","root",true),node("button","button","page",true)))) {
            var index=PermissionTree.index(rows);
            assertFalse(PermissionTree.enabledPath("button",index));
            assertEquals(List.of(),PermissionTree.menus(rows,Set.of("page"),true));
        }
    }

    private final SystemMapper mapper=mock(SystemMapper.class);
    private final SystemServiceImpl service=new SystemServiceImpl(mapper,mock(Access.class),mock(Sessions.class),mock(PasswordEncoder.class));
    private SystemDTO command(String kind,String parent) { return new ObjectMapper().convertValue(Map.of("name","自定义菜单","kind",kind,"parent_id",parent,"component","Logs","enabled",true,"sort_order",3),SystemDTO.class); }

    @Test void directoryCanBeNestedWithNoPageComponent() {
        when(mapper.get("permissions","root",false)).thenReturn(node("root","directory","",true));
        when(mapper.get("permissions","custom:child",false)).thenReturn(node("custom:child","directory","",true));
        when(mapper.validSuperAdmins()).thenReturn(1L);
        service.save("permissions","custom:child",command("directory","root"),null);
        verify(mapper).save(eq("permissions"),eq("custom:child"),argThat(fields->fields.get("parent_id").equals("root") && fields.get("component").equals("") && fields.get("route").equals("")),eq(false));
    }

    @Test void movingIntoOwnDescendantOrPageIsRejected() {
        when(mapper.get("permissions","root",false)).thenReturn(node("root","directory","",true));
        when(mapper.get("permissions","child",false)).thenReturn(node("child","directory","root",true));
        assertThrows(ApiException.class,()->service.save("permissions","root",command("directory","child"),null));
        when(mapper.get("permissions","page",false)).thenReturn(node("page","menu","",true));
        assertThrows(ApiException.class,()->service.save("permissions","root",command("directory","page"),null));
        verify(mapper,never()).save(anyString(),anyString(),anyMap(),anyBoolean());
    }

    @Test void nodesWithChildrenCannotChangeTypeAndButtonsNeedAPage() {
        when(mapper.get("permissions","root",false)).thenReturn(node("root","directory","",true));
        when(mapper.hasChildren("root")).thenReturn(true);
        assertThrows(ApiException.class,()->service.save("permissions","root",command("menu",""),null));
        assertThrows(ApiException.class,()->service.save("permissions",null,new ObjectMapper().convertValue(Map.of("id","new:button","name","按钮","kind","button","enabled",true),SystemDTO.class),null));
        verify(mapper,never()).save(anyString(),anyString(),anyMap(),anyBoolean());
    }
}
