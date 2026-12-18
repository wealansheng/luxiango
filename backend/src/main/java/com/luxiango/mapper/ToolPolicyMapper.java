package com.luxiango.mapper;

import org.springframework.stereotype.Repository;
import tools.jackson.databind.ObjectMapper;
import java.util.Map;

@Repository
public class ToolPolicyMapper extends Db {
    public ToolPolicyMapper(SqlMapper sql, ObjectMapper json) { super(sql, json); }
    public Map<String,Object> read() { return one("SELECT revision,config,updated_by,updated_at FROM agent_tool_policy WHERE id=1"); }
    public Map<String,Object> snapshot() { return object(String.valueOf(one("SELECT config FROM agent_tool_policy WHERE id=1").get("config"))); }
    public int save(Map<String,Object> config, String actor, long revision) {
        return update("UPDATE agent_tool_policy SET config=?,revision=revision+1,updated_by=?,updated_at=CURRENT_TIMESTAMP(3) WHERE id=1 AND revision=?",
                json(config), actor, revision);
    }
}
