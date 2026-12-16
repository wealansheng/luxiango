package com.luxiango.service;

import com.luxiango.common.*;
import org.springframework.security.core.context.SecurityContextHolder;
import java.util.Set;

public interface Access {
    static Identity current() { var auth=SecurityContextHolder.getContext().getAuthentication(); if(auth==null || !(auth.getPrincipal() instanceof Identity identity)) throw new ApiException(401,"UNAUTHORIZED","请先登录。"); return identity; }
    Set<String> permissions(String adminId);
    boolean superAdmin(String adminId);
    void require(String permission);
    void requireSuper();
}
