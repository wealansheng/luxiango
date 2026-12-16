package com.luxiango.service.impl;

import com.luxiango.common.*;
import com.luxiango.mapper.*;
import com.luxiango.service.*;

import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.stereotype.Service;
import java.util.*;

@Service
public class AccessImpl implements Access {
    private final RbacMapper db;
    public AccessImpl(RbacMapper db) { this.db = db; }
    public Set<String> permissions(String adminId) { return db.permissions(adminId); }
    public boolean superAdmin(String adminId) { return db.isSuper(adminId); }
    public void require(String permission) {
        Identity identity = Access.current();
        if (!identity.realm().equals("admin") || !superAdmin(identity.id()) && !permissions(identity.id()).contains(permission)) throw ApiException.forbidden();
    }
    public void requireSuper() { if (!Access.current().realm().equals("admin") || !superAdmin(Access.current().id())) throw ApiException.forbidden(); }
}
