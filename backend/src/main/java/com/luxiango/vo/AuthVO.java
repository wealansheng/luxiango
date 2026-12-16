package com.luxiango.vo;

import com.luxiango.mapper.Db;
import java.util.*;

public record AuthVO(String id,String username,String display_name,boolean must_change_password,String token,String csrf_token,
                     Set<String> permissions,boolean super_admin,List<Map<String,Object>> menus,List<String> providers,Object created_at,Object last_login_at) {
    @SuppressWarnings("unchecked") public static AuthVO from(Map<String,Object> row) {
        return new AuthVO((String)row.get("id"),(String)row.get("username"),(String)row.get("display_name"),Db.flag(row.get("must_change_password")),(String)row.get("token"),(String)row.get("csrf_token"),
                (Set<String>)row.getOrDefault("permissions",Set.of()),Db.flag(row.get("super_admin")),(List<Map<String,Object>>)row.getOrDefault("menus",List.of()),(List<String>)row.getOrDefault("providers",List.of()),row.get("created_at"),row.get("last_login_at"));
    }
}
