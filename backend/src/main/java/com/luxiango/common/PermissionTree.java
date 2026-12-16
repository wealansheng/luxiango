package com.luxiango.common;

import java.util.*;

/** Directory ancestry controls visibility; directories never grant access to their descendants. */
public final class PermissionTree {
    private PermissionTree() {}

    public static boolean enabledPath(String id,Map<String,Map<String,Object>> index) {
        var visited=new HashSet<String>();
        while(!id.isEmpty()) {
            var row=index.get(id);
            if(row==null || !visited.add(id) || !enabled(row.get("enabled"))) return false;
            id=Objects.toString(row.get("parent_id"),"");
        }
        return true;
    }

    public static Map<String,Map<String,Object>> index(List<Map<String,Object>> rows) {
        var index=new LinkedHashMap<String,Map<String,Object>>();
        for(var row:rows) index.put((String)row.get("id"),row);
        return index;
    }

    public static List<Map<String,Object>> menus(List<Map<String,Object>> rows,Set<String> granted,boolean superAdmin) {
        var index=index(rows);var visible=new HashSet<String>();
        for(var row:rows) {
            String id=(String)row.get("id");
            if(!"menu".equals(row.get("kind")) || !superAdmin && !granted.contains(id) || !enabledPath(id,index)) continue;
            visible.add(id);
            String parent=Objects.toString(row.get("parent_id"),"");
            while(!parent.isEmpty()) { visible.add(parent);parent=Objects.toString(index.get(parent).get("parent_id"),""); }
        }
        return rows.stream().filter(row->visible.contains(row.get("id"))).toList();
    }

    private static boolean enabled(Object value) { return Boolean.TRUE.equals(value) || value instanceof Number n && n.intValue()!=0; }
}
