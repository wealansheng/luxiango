package com.luxiango.service.impl;

import com.luxiango.common.*;
import com.luxiango.config.PlatformProperties;
import com.luxiango.mapper.*;
import com.luxiango.service.*;

import org.springframework.boot.ApplicationArguments;
import org.springframework.boot.ApplicationRunner;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import java.nio.charset.StandardCharsets;
import java.util.*;

@Service
public class AccountsImpl implements Accounts, ApplicationRunner {
    private final AccountMapper db; private final PasswordEncoder passwords; private final Sessions sessions; private final PlatformProperties config; private final RbacMapper rbac;
    public AccountsImpl(AccountMapper db, PasswordEncoder passwords, Sessions sessions, PlatformProperties config,RbacMapper rbac) { this.db=db; this.passwords=passwords; this.sessions=sessions; this.config=config; this.rbac=rbac; }
    @Override @Transactional public void run(ApplicationArguments args) {
        db.lockBootstrap();
        if(!db.hasAdmins() && !config.bootstrapPassword.isBlank()) {
            String id=Db.id();
            db.createAdmin(id,Credentials.username(config.bootstrapUsername),"超级管理员",passwords.encode(Credentials.password(config.bootstrapPassword)));
        }
    }
    @Transactional public String register(String name,String secret) {
        String normalized=Credentials.username(name), id=Db.id();
        db.createUser(id,normalized,normalized,passwords.encode(Credentials.password(secret)));
        db.createIdentity(Db.id(),id,"password",normalized);
        return id;
    }
    public String authenticate(String realm,String name,String secret) {
        String normalized=Credentials.username(name); Credentials.password(secret);
        String table=realm.equals("admin")?"sys_admin":"app_user";
        var rows=db.credentials(realm,normalized);
        // A fixed BCrypt hash keeps missing-account checks on the same expensive path.
        String hash=rows.isEmpty() || rows.getFirst().get("password_hash")==null ? "$2a$12$R9h/cIPz0gi.URNNX3kh2OPST9/PgBkqquzi.Ss7KIUgO2t0jWMUW" : (String)rows.getFirst().get("password_hash");
        boolean matches=passwords.matches(secret,hash);
        if(rows.isEmpty() || !matches) throw new ApiException(401,"INVALID_CREDENTIALS","用户名或密码错误。");
        if(!Db.flag(rows.getFirst().get("enabled"))) throw new ApiException(403,"ACCOUNT_DISABLED","账号已被停用。");
        return (String)rows.getFirst().get("id");
    }
    @Transactional public String wechat(String openId) {
        String subject=config.wechatAppId+":"+openId;
        var rows=db.wechat(subject);
        if(!rows.isEmpty()) {
            if(!Db.flag(rows.getFirst().get("enabled"))) throw new ApiException(403,"ACCOUNT_DISABLED","账号已被停用。");
            return (String)rows.getFirst().get("id");
        }
        String id=Db.id();
        db.createUser(id,null,"微信用户 "+id.substring(0,6),null);
        db.createIdentity(Db.id(),id,"wechat",subject);
        return id;
    }
    @Transactional public void changePassword(Identity identity,String oldSecret,String newSecret) {
        String table=identity.realm().equals("admin")?"sys_admin":"app_user";
        var row=db.lockPassword(identity.realm(),identity.id());
        if(row.get("password_hash")==null || oldSecret==null || !passwords.matches(oldSecret,(String)row.get("password_hash"))) throw ApiException.bad("原密码错误；微信用户请先绑定用户名密码。");
        db.password(identity.realm(),identity.id(),passwords.encode(Credentials.password(newSecret)));
        sessions.revoke(identity.realm(),identity.id());
    }
    @Transactional public String bind(Identity identity,String name,String secret) {
        String normalized=Credentials.username(name); Credentials.password(secret);
        // Serialise identity merges; check both credentials while the rows are locked.
        db.lockBootstrap();
        var source=db.lockUser(identity.id());
        if(!Db.flag(source.get("enabled"))) throw ApiException.forbidden();
        if(!db.hasWechat(identity.id())) throw ApiException.bad("请在已登录的微信小程序内绑定账号。");
        var existing=db.lockUsername(normalized);
        if(existing.isEmpty()) {
            if(source.get("username")!=null) throw ApiException.bad("当前账号已设置用户名，请使用修改密码功能。");
            db.setUsername(identity.id(),normalized,passwords.encode(secret));
            db.createIdentity(Db.id(),identity.id(),"password",normalized);
            sessions.revoke("user",identity.id());
            return identity.id();
        }
        var target=existing.getFirst(); String targetId=(String)target.get("id");
        if(targetId.equals(identity.id())) throw ApiException.bad("当前账号已完成绑定。");
        if(source.get("username")!=null || !Db.flag(target.get("enabled")) || Db.flag(target.get("must_change_password")) || target.get("password_hash")==null || !passwords.matches(secret,(String)target.get("password_hash"))) throw ApiException.bad("目标账号不可绑定或密码错误。");
        if(db.hasWechat(targetId)) throw new ApiException(409,"IDENTITY_CONFLICT","该账号已绑定其他微信身份。");
        if(db.hasActiveRequests(identity.id(),targetId)) throw new ApiException(409,"CONVERSATION_BUSY","请等待当前回复结束后再绑定。");
        db.merge(identity.id(),targetId);
        sessions.revoke("user",identity.id()); sessions.revoke("user",targetId);
        return targetId;
    }
    public Map<String,Object> profile(Identity identity) {
        var value=new LinkedHashMap<>(db.profile(identity.realm(),identity.id()));
        if(identity.realm().equals("admin")) {
            var permissions=rbac.permissions(identity.id()); boolean superAdmin=rbac.isSuper(identity.id());
            value.put("permissions",permissions); value.put("super_admin",superAdmin);
            value.put("menus",rbac.menus().stream().filter(row->superAdmin || permissions.contains(row.get("id"))).toList());
        } else value.put("providers",db.providers(identity.id()));
        return value;
    }
}
