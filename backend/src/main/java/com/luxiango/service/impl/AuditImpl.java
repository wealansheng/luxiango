package com.luxiango.service.impl;

import com.luxiango.common.*;
import com.luxiango.mapper.*;
import com.luxiango.service.*;

import jakarta.servlet.http.HttpServletRequest;
import org.springframework.stereotype.Service;

@Service
public class AuditImpl implements Audit {
    private final AuditMapper db;
    public AuditImpl(AuditMapper db) { this.db = db; }
    public void record(HttpServletRequest request, String category, String realm, String actor, String name,
                       String action, String target, boolean success) {
        // Never store request bodies, passwords, cookies, tokens, or provider responses.
        db.insert(Db.id(),category,realm,actor,name==null?"":name,action,target==null?"":target,success,request.getRemoteAddr(),String.valueOf(request.getAttribute("request_id")));
    }
}
