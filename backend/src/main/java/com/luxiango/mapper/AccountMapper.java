package com.luxiango.mapper;


import org.springframework.stereotype.Repository;
import tools.jackson.databind.ObjectMapper;
import java.util.*;
import com.baomidou.mybatisplus.core.toolkit.Wrappers;
import com.luxiango.entity.*;
import com.luxiango.mapper.entity.*;

@Repository
public class AccountMapper extends Db {
    private final AppUserEntityMapper users;private final AdminEntityMapper admins;private final UserIdentityEntityMapper identities;private final ConversationEntityMapper conversations;private final ChatExecutionEntityMapper requests;
    public AccountMapper(SqlMapper sql,ObjectMapper mapper,AppUserEntityMapper users,AdminEntityMapper admins,UserIdentityEntityMapper identities,ConversationEntityMapper conversations,ChatExecutionEntityMapper requests) { super(sql,mapper);this.users=users;this.admins=admins;this.identities=identities;this.conversations=conversations;this.requests=requests; }
    private String table(String realm) { return realm.equals("admin")?"sys_admin":"app_user"; }
    public void lockBootstrap() { one("SELECT id FROM sys_role WHERE code='super_admin' FOR UPDATE"); }
    public boolean hasAdmins() { return count("SELECT COUNT(*) FROM sys_admin")>0; }
    public void createAdmin(String id,String username,String name,String hash) { update("INSERT INTO sys_admin(id,username,display_name,password_hash) VALUES(?,?,?,?)",id,username,name,hash); update("INSERT INTO sys_admin_role(admin_id,role_id) SELECT ?,id FROM sys_role WHERE code='super_admin'",id); }
    public void createUser(String id,String username,String name,String hash) { var user=new AppUserEntity();user.setId(id);user.setUsername(username);user.setDisplayName(name);user.setPasswordHash(hash);users.insert(user); }
    public void createIdentity(String id,String user,String provider,String subject) { var identity=new UserIdentityEntity();identity.setId(id);identity.setUserId(user);identity.setProvider(provider);identity.setSubject(subject);identities.insert(identity); }
    public List<Map<String,Object>> credentials(String realm,String name) { return realm.equals("admin")?admins.selectList(Wrappers.<AdminEntity>lambdaQuery().eq(AdminEntity::getUsername,name)).stream().map(Db::entityMap).toList():users.selectList(Wrappers.<AppUserEntity>lambdaQuery().eq(AppUserEntity::getUsername,name)).stream().map(Db::entityMap).toList(); }
    public List<Map<String,Object>> wechat(String subject) { return list("SELECT u.id,u.enabled FROM app_identity i JOIN app_user u ON u.id=i.user_id WHERE i.provider='wechat' AND i.subject=?",subject); }
    public Map<String,Object> lockUser(String id) { var user=users.selectOne(Wrappers.<AppUserEntity>lambdaQuery().eq(AppUserEntity::getId,id).last("FOR UPDATE"));if(user==null) throw com.luxiango.common.ApiException.missing();return entityMap(user); }
    public List<Map<String,Object>> lockUsername(String name) { return users.selectList(Wrappers.<AppUserEntity>lambdaQuery().eq(AppUserEntity::getUsername,name).last("FOR UPDATE")).stream().map(Db::entityMap).toList(); }
    public Map<String,Object> lockPassword(String realm,String id) { return one("SELECT password_hash FROM "+table(realm)+" WHERE id=? FOR UPDATE",id); }
    public boolean hasWechat(String id) { return identities.exists(Wrappers.<UserIdentityEntity>lambdaQuery().eq(UserIdentityEntity::getUserId,id).eq(UserIdentityEntity::getProvider,"wechat")); }
    public boolean hasActiveRequests(String first,String second) { return requests.exists(Wrappers.<ChatExecutionEntity>lambdaQuery().in(ChatExecutionEntity::getUserId,List.of(first,second)).eq(ChatExecutionEntity::getStatus,"streaming")); }
    public void password(String realm,String id,String hash) { if(realm.equals("admin")) admins.update(Wrappers.<AdminEntity>lambdaUpdate().eq(AdminEntity::getId,id).set(AdminEntity::getPasswordHash,hash).set(AdminEntity::getMustChangePassword,false));else users.update(Wrappers.<AppUserEntity>lambdaUpdate().eq(AppUserEntity::getId,id).set(AppUserEntity::getPasswordHash,hash).set(AppUserEntity::getMustChangePassword,false)); }
    public void setUsername(String id,String username,String hash) { users.update(Wrappers.<AppUserEntity>lambdaUpdate().eq(AppUserEntity::getId,id).set(AppUserEntity::getUsername,username).set(AppUserEntity::getPasswordHash,hash).set(AppUserEntity::getMustChangePassword,false)); }
    public void merge(String source,String target) {
        identities.update(Wrappers.<UserIdentityEntity>lambdaUpdate().eq(UserIdentityEntity::getUserId,source).eq(UserIdentityEntity::getProvider,"wechat").set(UserIdentityEntity::getUserId,target));
        conversations.update(Wrappers.<ConversationEntity>lambdaUpdate().eq(ConversationEntity::getUserId,source).set(ConversationEntity::getUserId,target));
        requests.update(Wrappers.<ChatExecutionEntity>lambdaUpdate().eq(ChatExecutionEntity::getUserId,source).set(ChatExecutionEntity::getUserId,target));
        users.update(Wrappers.<AppUserEntity>lambdaUpdate().eq(AppUserEntity::getId,source).set(AppUserEntity::getEnabled,false).set(AppUserEntity::getMergedInto,target));
    }
    public Map<String,Object> sessionAccount(String realm,String id) { return one("SELECT id,username,display_name,enabled,must_change_password,auth_version FROM "+table(realm)+" WHERE id=?",id); }
    public List<Map<String,Object>> sessionStatus(String realm,String id) { return list("SELECT enabled,auth_version,display_name,must_change_password FROM "+table(realm)+" WHERE id=?",id); }
    public void loginTime(String realm,String id) { update("UPDATE "+table(realm)+" SET last_login_at=CURRENT_TIMESTAMP(3) WHERE id=?",id); }
    public void revoke(String realm,String id) { update("UPDATE "+table(realm)+" SET auth_version=auth_version+1 WHERE id=?",id); }
    public Map<String,Object> profile(String realm,String id) { return one("SELECT id,username,display_name,must_change_password,created_at,last_login_at FROM "+table(realm)+" WHERE id=?",id); }
    public List<String> providers(String id) { return strings("SELECT provider FROM app_identity WHERE user_id=?",id); }
}
