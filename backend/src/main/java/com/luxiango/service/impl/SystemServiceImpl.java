package com.luxiango.service.impl;
import com.luxiango.common.*;
import com.luxiango.mapper.*;
import com.luxiango.service.*;
import com.luxiango.dto.SystemDTO;
import com.luxiango.vo.*;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import java.util.*;

@Service
public class SystemServiceImpl implements SystemService {
    private static final Set<String> MENU_ICONS=Set.of("Folder","Setting","TrendCharts","DocumentChecked","Monitor","Grid","User","ChatDotRound","DataAnalysis","Document","Menu","Lock");
    public static final Map<String,String> COMPONENTS=Map.ofEntries(Map.entry("Dashboard","/dashboard"),Map.entry("Admins","/admins"),Map.entry("Roles","/roles"),Map.entry("Permissions","/permissions"),Map.entry("Dictionaries","/dictionaries"),Map.entry("Users","/users"),Map.entry("Conversations","/conversations"),Map.entry("Usage","/usage"),Map.entry("Requests","/requests"),Map.entry("Logs","/logs"),Map.entry("Online","/online"),Map.entry("Services","/services"),Map.entry("ServiceManagement","/service-management"));
    private final SystemMapper mapper;private final Access access;private final Sessions sessions;private final PasswordEncoder passwords;
    public SystemServiceImpl(SystemMapper mapper,Access access,Sessions sessions,PasswordEncoder passwords) { this.mapper=mapper;this.access=access;this.sessions=sessions;this.passwords=passwords; }
    public PageVO<Map<String,Object>> list(String resource,String q,int page,int size,String dictionary) { access.require(SystemService.permission(resource,false));return mapper.search(resource,q,page,size,dictionary); }
    private boolean rbac(String resource) { return Set.of("admins","roles","permissions").contains(resource); }
    private void guard() { if(mapper.validSuperAdmins()==0) throw new ApiException(409,"LAST_SUPER_ADMIN","必须保留至少一位有效超级管理员。"); }
    private List<String> ids(List<String> ids) { if(ids==null || ids.size()>100 || ids.stream().anyMatch(s->s==null || s.length()>100)) throw ApiException.bad("请选择有效的角色或权限。");return ids.stream().distinct().toList(); }
    private void validateParent(String id,String kind,String parent) {
        if(parent.isEmpty()) { if(kind.equals("button")) throw ApiException.bad("请选择按钮所属的页面菜单。");return; }
        var visited=new HashSet<String>();visited.add(id);
        boolean direct=true;
        while(!parent.isEmpty()) {
            if(!visited.add(parent)) throw ApiException.bad("不能选择自身或子级作为上级菜单。");
            var row=mapper.get("permissions",parent,false);
            String expected=direct && kind.equals("button")?"menu":"directory";
            if(!expected.equals(row.get("kind"))) throw ApiException.bad(kind.equals("button")?"按钮只可关联页面菜单。":"目录和页面的上级必须是目录。");
            parent=Objects.toString(row.get("parent_id"),"");direct=false;
        }
    }
    @Transactional public IdVO save(String resource,String id,SystemDTO dto,String dictionary) {
        access.require(SystemService.permission(resource,true)); if(rbac(resource)) { access.requireSuper();mapper.lockRbac(); }
        boolean create=id==null;var body=dto.values();var fields=new LinkedHashMap<String,Object>();
        if(!create) { var old=mapper.get(resource,id,true);if(resource.equals("items") && !Objects.equals(dictionary,old.get("dictionary_id"))) throw ApiException.missing();if(resource.equals("users") && old.get("merged_into")!=null) throw ApiException.missing(); }
        else id=resource.equals("permissions")?Db.text(body,"id",3,100):Db.id();
        switch(resource) {
            case "admins","users" -> {
                if(resource.equals("users") && create) throw ApiException.forbidden();
                fields.put("display_name",Db.text(body,"display_name",1,80));fields.put("enabled",Db.bool(body,"enabled"));
                if(create) { fields.put("username",Credentials.username(dto.username()));fields.put("password_hash",passwords.encode(Credentials.password(dto.password()))); }
            }
            case "roles","dictionaries" -> {
                fields.put("name",Db.text(body,"name",1,80));
                if(create) { String code=Db.text(body,"code",2,64);if(!code.matches("[a-z][a-z0-9_]{1,63}") || code.equals("super_admin")) throw ApiException.bad("编码格式无效。");fields.put("code",code); }
                if(resource.equals("roles")) fields.put("enabled",Db.bool(body,"enabled"));
            }
            case "permissions" -> {
                if(!id.matches("[a-z][a-z0-9_:]{2,99}")) throw ApiException.bad("权限编码无效。");
                String kind=Db.text(body,"kind",1,20),component=dto.component()==null?"":dto.component(),parent=dto.parent_id()==null?"":dto.parent_id();
                if(!Set.of("directory","menu","button").contains(kind)) throw ApiException.bad("权限类型无效。");
                String route=kind.equals("menu")?COMPONENTS.get(component):"";if(route==null) throw ApiException.bad("请选择已注册的页面组件。");
                if(!create && !Objects.equals(kind,mapper.get("permissions",id,false).get("kind")) && mapper.hasChildren(id)) throw ApiException.bad("请先移走子菜单或按钮，再修改类型。");
                validateParent(id,kind,parent);
                if(dto.icon()!=null || create || kind.equals("button")) {
                    String icon=kind.equals("button") || dto.icon()==null?"":dto.icon();
                    if(!icon.isEmpty() && !MENU_ICONS.contains(icon)) throw ApiException.bad("请选择有效的菜单图标。");
                    fields.put("icon",icon);
                }
                fields.putAll(Map.of("name",Db.text(body,"name",1,80),"kind",kind,"component",kind.equals("menu")?component:"","route",route,"parent_id",parent,"sort_order",dto.sort_order()==null?0:dto.sort_order(),"enabled",Db.bool(body,"enabled")));
            }
            case "items" -> { mapper.get("dictionaries",dictionary,false);fields.putAll(Map.of("dictionary_id",dictionary,"label",Db.text(body,"label",1,100),"value",Db.text(body,"value",1,100),"sort_order",dto.sort_order()==null?0:dto.sort_order(),"enabled",Db.bool(body,"enabled"))); }
            default -> throw ApiException.missing();
        }
        mapper.save(resource,id,fields,create);
        if(resource.equals("admins")) mapper.adminRoles(id,ids(dto.role_ids()));
        if(resource.equals("roles")) mapper.rolePermissions(id,ids(dto.permission_ids()));
        if(rbac(resource)) guard();
        if(!create && Set.of("admins","users").contains(resource)) sessions.revoke(resource.equals("admins")?"admin":"user",id);
        return new IdVO(id);
    }
    @Transactional public SuccessVO delete(String resource,String id,String dictionary) {
        access.require(SystemService.permission(resource,true));if(rbac(resource)) { access.requireSuper();mapper.lockRbac(); }
        if(resource.equals("users")) throw ApiException.forbidden();
        var row=mapper.get(resource,id,true);
        if(resource.equals("roles") && Db.flag(row.get("built_in"))) throw ApiException.bad("内置角色不可删除。");
        if(resource.equals("permissions") && mapper.hasChildren(id)) throw ApiException.bad("请先移走或删除子菜单和按钮权限。");
        if(resource.equals("items") && !Objects.equals(dictionary,row.get("dictionary_id"))) throw ApiException.missing();
        if(resource.equals("admins")) sessions.revoke("admin",id);
        mapper.delete(resource,id);if(rbac(resource)) guard();return new SuccessVO();
    }
    @Transactional public SuccessVO reset(String resource,String id,String password) {
        if(!Set.of("admins","users").contains(resource)) throw ApiException.missing();access.require(SystemService.permission(resource,true));
        if(resource.equals("admins")) { access.requireSuper();mapper.lockRbac(); }
        var row=mapper.get(resource,id,true);if(row.get("username")==null) throw ApiException.bad("该微信用户尚未设置用户名密码。");
        mapper.save(resource,id,Map.of("password_hash",passwords.encode(Credentials.password(password)),"must_change_password",true),false);
        sessions.revoke(resource.equals("admins")?"admin":"user",id);return new SuccessVO();
    }
}
