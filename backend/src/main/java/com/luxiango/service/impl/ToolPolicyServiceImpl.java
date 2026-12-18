package com.luxiango.service.impl;

import com.luxiango.common.*;
import com.luxiango.mapper.ToolPolicyMapper;
import com.luxiango.service.ToolPolicyService;
import com.luxiango.service.Access;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import java.util.*;

@Service
public class ToolPolicyServiceImpl implements ToolPolicyService {
    private final ToolPolicyMapper db;
    public ToolPolicyServiceImpl(ToolPolicyMapper db) { this.db = db; }

    public Map<String,Object> read() {
        var row = db.read();
        var stored = db.object(String.valueOf(row.get("config")));
        row.put("config", stored.isEmpty() ? ToolPolicy.defaults() : ToolPolicy.validate(stored));
        row.put("defaults", ToolPolicy.defaults());
        row.put("catalog", ToolPolicy.catalog());
        return row;
    }

    /** Read once for each internal request, including clarification resumes. */
    public Map<String,Object> snapshot() {
        var stored = db.snapshot();
        return stored.isEmpty() ? ToolPolicy.defaults() : ToolPolicy.validate(stored);
    }

    @Transactional
    public Map<String,Object> save(Map<String,Object> body) {
        if (body == null || !body.keySet().equals(Set.of("revision", "config"))
                || !(body.get("revision") instanceof Number revision) || !ToolPolicy.integer(revision) || revision.longValue() < 0
                || !(body.get("config") instanceof Map<?,?> raw))
            throw ApiException.bad("配置版本或内容无效。");
        var config = new LinkedHashMap<String,Object>();
        raw.forEach((key,value) -> config.put(String.valueOf(key), value));
        ToolPolicy.validate(config);
        int changed = db.save(config, Access.current().name(), revision.longValue());
        if (changed == 0) throw new ApiException(409, "CONFIG_CONFLICT", "配置已被其他管理员更新，请重新加载后修改。");
        return read();
    }
}
