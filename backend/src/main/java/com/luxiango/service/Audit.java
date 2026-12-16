package com.luxiango.service;

import jakarta.servlet.http.HttpServletRequest;

public interface Audit {
    void record(HttpServletRequest request,String category,String realm,String actor,String name,String action,String target,boolean success);
}
