package com.luxiango.mapper;

import com.luxiango.common.*;
import com.luxiango.vo.PageVO;

import org.springframework.stereotype.Repository;
import tools.jackson.databind.ObjectMapper;
import java.util.*;
import com.baomidou.mybatisplus.core.mapper.BaseMapper;
import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.baomidou.mybatisplus.core.toolkit.Wrappers;
import com.luxiango.entity.*;
import com.luxiango.mapper.entity.*;
import org.springframework.beans.PropertyAccessorFactory;

@Repository
public class SystemMapper extends Db {
    private static final Map<String,String> TABLES=Map.of("admins","sys_admin","roles","sys_role","permissions","sys_permission","users","app_user","dictionaries","sys_dictionary","items","sys_dictionary_item");
    private static final Map<String,Set<String>> COLUMNS=Map.of(
        "admins",Set.of("username","display_name","password_hash","enabled","must_change_password"),
        "roles",Set.of("name","code","enabled"),"permissions",Set.of("name","kind","route","component","icon","parent_id","sort_order","enabled"),
        "users",Set.of("display_name","enabled","password_hash","must_change_password"),"dictionaries",Set.of("code","name"),
        "items",Set.of("dictionary_id","label","value","enabled","sort_order"));
    private final AdminEntityMapper admins;private final RoleEntityMapper roles;private final PermissionEntityMapper permissions;private final AppUserEntityMapper users;private final DictionaryEntityMapper dictionaries;private final DictionaryItemEntityMapper items;
    public SystemMapper(SqlMapper sql,ObjectMapper mapper,AdminEntityMapper admins,RoleEntityMapper roles,PermissionEntityMapper permissions,AppUserEntityMapper users,DictionaryEntityMapper dictionaries,DictionaryItemEntityMapper items) { super(sql,mapper);this.admins=admins;this.roles=roles;this.permissions=permissions;this.users=users;this.dictionaries=dictionaries;this.items=items; }
    private String table(String resource) { String table=TABLES.get(resource); if(table==null) throw ApiException.missing(); return table; }
    public Map<String,Object> get(String resource,String id,boolean lock) { return one("SELECT * FROM "+table(resource)+" WHERE id=?"+(lock?" FOR UPDATE":""),id); }
    private <T> PageVO<Map<String,Object>> pageEntities(BaseMapper<T> mapper,LambdaQueryWrapper<T> query,int page,int size) {
        page=Math.clamp(page,1,100000);size=Math.clamp(size,1,100);long total=mapper.selectCount(query.clone());
        var rows=mapper.selectList(query.last("LIMIT "+size+" OFFSET "+((page-1)*size))).stream().map(Db::entityMap).toList();
        return new PageVO<>(rows,total,page,size);
    }
    public PageVO<Map<String,Object>> search(String resource,String q,int page,int size,String dictionary) {
        var result=switch(resource) {
            case "admins"->pageEntities(admins,Wrappers.<AdminEntity>lambdaQuery().and(w->w.like(AdminEntity::getDisplayName,q).or().like(AdminEntity::getUsername,q).or().eq(AdminEntity::getId,q)).orderByDesc(AdminEntity::getCreatedAt),page,size);
            case "roles"->pageEntities(roles,Wrappers.<RoleEntity>lambdaQuery().and(w->w.like(RoleEntity::getName,q).or().eq(RoleEntity::getId,q)).orderByDesc(RoleEntity::getCreatedAt),page,size);
            case "permissions"->pageEntities(permissions,Wrappers.<PermissionEntity>lambdaQuery().and(w->w.like(PermissionEntity::getName,q).or().eq(PermissionEntity::getId,q)).orderByAsc(PermissionEntity::getSortOrder,PermissionEntity::getId),page,size);
            case "users"->pageEntities(users,Wrappers.<AppUserEntity>lambdaQuery().isNull(AppUserEntity::getMergedInto).and(w->w.like(AppUserEntity::getDisplayName,q).or().like(AppUserEntity::getUsername,q).or().eq(AppUserEntity::getId,q)).orderByDesc(AppUserEntity::getCreatedAt),page,size);
            case "dictionaries"->pageEntities(dictionaries,Wrappers.<DictionaryEntity>lambdaQuery().and(w->w.like(DictionaryEntity::getName,q).or().eq(DictionaryEntity::getId,q)).orderByDesc(DictionaryEntity::getCreatedAt),page,size);
            case "items"->pageEntities(items,Wrappers.<DictionaryItemEntity>lambdaQuery().eq(DictionaryItemEntity::getDictionaryId,dictionary).and(w->w.like(DictionaryItemEntity::getLabel,q).or().eq(DictionaryItemEntity::getId,q)).orderByAsc(DictionaryItemEntity::getSortOrder),page,size);
            default->throw ApiException.missing();
        };
        for(var row:result.items()) {
            row.remove("password_hash");row.remove("auth_version");row.remove("merged_into");
            if(resource.equals("admins")) row.put("role_ids",strings("SELECT role_id FROM sys_admin_role WHERE admin_id=?",row.get("id")));
            if(resource.equals("roles")) row.put("permission_ids",strings("SELECT permission_id FROM sys_role_permission WHERE role_id=?",row.get("id")));
            if(resource.equals("users")) row.put("providers",strings("SELECT provider FROM app_identity WHERE user_id=?",row.get("id")));
        }
        return result;
    }
    private <T> void saveEntity(BaseMapper<T> mapper,T entity,String id,Map<String,Object> values,boolean create) {
        var bean=PropertyAccessorFactory.forBeanPropertyAccess(entity);bean.setPropertyValue("id",id);
        values.forEach((column,value)->{StringBuilder property=new StringBuilder();boolean uppercase=false;for(char c:column.toCharArray()) {if(c=='_') uppercase=true;else {property.append(uppercase?Character.toUpperCase(c):c);uppercase=false;}}bean.setPropertyValue(property.toString(),value);});
        int affected=create?mapper.insert(entity):mapper.updateById(entity);if(affected==0) throw ApiException.missing();
    }
    public void save(String resource,String id,Map<String,Object> values,boolean create) {
        if(values.isEmpty() || !COLUMNS.get(resource).containsAll(values.keySet())) throw new IllegalArgumentException("Unregistered database field");
        switch(resource) {
            case "admins"->saveEntity(admins,new AdminEntity(),id,values,create);case "roles"->saveEntity(roles,new RoleEntity(),id,values,create);
            case "permissions"->saveEntity(permissions,new PermissionEntity(),id,values,create);case "users"->saveEntity(users,new AppUserEntity(),id,values,create);
            case "dictionaries"->saveEntity(dictionaries,new DictionaryEntity(),id,values,create);case "items"->saveEntity(items,new DictionaryItemEntity(),id,values,create);
            default->throw ApiException.missing();
        }
    }
    public void delete(String resource,String id) { int affected=switch(resource) {case "admins"->admins.deleteById(id);case "roles"->roles.deleteById(id);case "permissions"->permissions.deleteById(id);case "dictionaries"->dictionaries.deleteById(id);case "items"->items.deleteById(id);default->throw ApiException.forbidden();};if(affected==0) throw ApiException.missing(); }
    public void lockRbac() { one("SELECT id FROM sys_role WHERE code='super_admin' FOR UPDATE"); }
    public long validSuperAdmins() { return count("SELECT COUNT(DISTINCT a.id) FROM sys_admin a JOIN sys_admin_role ar ON ar.admin_id=a.id JOIN sys_role r ON r.id=ar.role_id WHERE a.enabled=TRUE AND r.enabled=TRUE AND r.code='super_admin'"); }
    public void adminRoles(String id,List<String> roles) { for(String role:roles) get("roles",role,false); update("DELETE FROM sys_admin_role WHERE admin_id=?",id); for(String role:roles) update("INSERT INTO sys_admin_role(admin_id,role_id) VALUES(?,?)",id,role); }
    public void rolePermissions(String id,List<String> permissions) { for(String permission:permissions) get("permissions",permission,false); update("DELETE FROM sys_role_permission WHERE role_id=?",id); for(String permission:permissions) update("INSERT INTO sys_role_permission(role_id,permission_id) VALUES(?,?)",id,permission); }
    public boolean hasChildren(String id) { return count("SELECT COUNT(*) FROM sys_permission WHERE parent_id=?",id)>0; }
}
