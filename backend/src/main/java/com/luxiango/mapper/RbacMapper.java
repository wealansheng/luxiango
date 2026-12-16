package com.luxiango.mapper;


import org.springframework.stereotype.Repository;
import tools.jackson.databind.ObjectMapper;
import java.util.*;

@Repository
public class RbacMapper extends Db {
    public RbacMapper(SqlMapper sql,ObjectMapper mapper) { super(sql,mapper); }
    public Set<String> permissions(String admin) { return new HashSet<>(strings("SELECT DISTINCT p.id FROM sys_permission p JOIN sys_role_permission rp ON rp.permission_id=p.id JOIN sys_role r ON r.id=rp.role_id JOIN sys_admin_role ar ON ar.role_id=r.id WHERE ar.admin_id=? AND r.enabled=TRUE AND p.enabled=TRUE",admin)); }
    public boolean isSuper(String admin) { return count("SELECT COUNT(*) FROM sys_admin_role ar JOIN sys_role r ON r.id=ar.role_id WHERE ar.admin_id=? AND r.code='super_admin' AND r.enabled=TRUE",admin)>0; }
    public List<Map<String,Object>> menus() { return list("SELECT id,name,route,component,parent_id,sort_order FROM sys_permission WHERE kind='menu' AND enabled=TRUE ORDER BY sort_order,id"); }
}
