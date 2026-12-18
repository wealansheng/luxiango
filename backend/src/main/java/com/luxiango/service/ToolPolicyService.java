package com.luxiango.service;

import java.util.Map;

public interface ToolPolicyService {
    Map<String,Object> read();
    Map<String,Object> snapshot();
    Map<String,Object> save(Map<String,Object> body);
}
