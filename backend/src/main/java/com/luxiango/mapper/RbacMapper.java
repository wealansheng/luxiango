package com.luxiango.mapper;


import org.springframework.stereotype.Repository;
import tools.jackson.databind.ObjectMapper;
import java.util.*;
import com.luxiango.common.PermissionTree;
import com.luxiango.entity.PermissionEntity;
import com.luxiango.mapper.entity.PermissionEntityMapper;
import com.baomidou.mybatisplus.core.toolkit.Wrappers;

@Repository
public class RbacMapper extends Db {
    private final PermissionEntityMapper permissionMapper;
    public RbacMapper(SqlMapper sql,ObjectMapper mapper,PermissionEntityMapper permissionMapper) { super(sql,mapper);this.permissionMapper=permissionMapper; }
    private List<Map<String,Object>> permissionRows() { return permissionMapper.selectList(Wrappers.<PermissionEntity>lambdaQuery().orderByAsc(PermissionEntity::getSortOrder,PermissionEntity::getId)).stream().map(Db::entityMap).toList(); }
    public Set<String> permissions(String admin) {
        var granted=new HashSet<>(strings("SELECT DISTINCT p.id FROM sys_permission p JOIN sys_role_permission rp ON rp.permission_id=p.id JOIN sys_role r ON r.id=rp.role_id JOIN sys_admin_role ar ON ar.role_id=r.id WHERE ar.admin_id=? AND r.enabled=TRUE AND p.enabled=TRUE",admin));
        var index=PermissionTree.index(permissionRows());granted.removeIf(id->!PermissionTree.enabledPath(id,index));return granted;
    }
    public boolean isSuper(String admin) { return count("SELECT COUNT(*) FROM sys_admin_role ar JOIN sys_role r ON r.id=ar.role_id WHERE ar.admin_id=? AND r.code='super_admin' AND r.enabled=TRUE",admin)>0; }
    public List<Map<String,Object>> menus(Set<String> granted,boolean superAdmin) { return PermissionTree.menus(permissionRows(),granted,superAdmin); }
}
