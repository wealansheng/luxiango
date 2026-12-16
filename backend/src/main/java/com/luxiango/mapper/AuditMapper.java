package com.luxiango.mapper;


import org.springframework.stereotype.Repository;

@Repository
public class AuditMapper {
    private final SqlMapper sql;
    public AuditMapper(SqlMapper sql) { this.sql=sql; }
    public void insert(String id,String category,String realm,String actor,String name,String action,String target,boolean success,String ip,String request) {
        sql.execute("INSERT INTO audit_log(id,category,realm,actor_id,actor_name,action,target_id,success,ip,request_id) VALUES(?,?,?,?,?,?,?,?,?,?)",id,category,realm,actor,name,action,target,success,ip,request);
    }
}
