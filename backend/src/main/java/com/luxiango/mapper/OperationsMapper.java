package com.luxiango.mapper;
import com.luxiango.vo.PageVO;
import com.luxiango.common.CallUsage;

import org.springframework.stereotype.Repository;
import tools.jackson.databind.ObjectMapper;
import java.sql.Timestamp;
import java.util.*;

@Repository
public class OperationsMapper extends Db {
    public OperationsMapper(SqlMapper sql,ObjectMapper json) { super(sql,json); }
    public PageVO<Map<String,Object>> search(String resource,String q,String user,String status,String model,String category,Timestamp from,Timestamp to,int page,int size,boolean content) {
        String table,where,columns="*";var args=new ArrayList<Object>();
        switch(resource) {
            case "conversations" -> {
                table="chat_conversation c";columns="c.*,(SELECT r.status FROM chat_request r WHERE r.conversation_id=c.id ORDER BY r.created_at DESC LIMIT 1) AS status";
                where="c.created_at>=? AND c.created_at<? AND (?='' OR c.user_id=?) AND (c.title LIKE ?"+(content?" OR EXISTS(SELECT 1 FROM chat_turn t WHERE t.conversation_id=c.id AND (t.user_text LIKE ? OR t.assistant_text LIKE ?))":"")+") AND (?='' OR EXISTS(SELECT 1 FROM chat_request r WHERE r.conversation_id=c.id AND r.status=?))";
                args.addAll(Arrays.asList(from,to,user,user,"%"+q+"%"));if(content) args.addAll(List.of("%"+q+"%","%"+q+"%"));args.addAll(List.of(status,status));
            }
            case "requests" -> { table="chat_request";where="created_at>=? AND created_at<? AND (?='' OR user_id=?) AND (?='' OR status=? OR (?='error' AND status IN ('failed','timeout','interrupted'))) AND (?='' OR model=?) AND (?='' OR id=? OR conversation_id=? OR error_code LIKE ?)";args.addAll(Arrays.asList(from,to,user,user,status,status,status,model,model,q,q,q,"%"+q+"%")); }
            case "logs" -> { table="audit_log";where="created_at>=? AND created_at<? AND (?='' OR category=?) AND (actor_name LIKE ? OR action LIKE ? OR request_id=?)";args.addAll(Arrays.asList(from,to,category,category,"%"+q+"%","%"+q+"%",q)); }
            default -> throw new IllegalArgumentException("Unknown operation resource");
        }
        long total=count("SELECT COUNT(*) FROM "+table+" WHERE "+where,args.toArray());size=Math.clamp(size,1,100);page=Math.clamp(page,1,100000);args.add(size);args.add((page-1)*size);
        var rows=list("SELECT "+columns+" FROM "+table+" WHERE "+where+" ORDER BY created_at DESC,id LIMIT ? OFFSET ?",args.toArray());
        if(resource.equals("requests")) for(var row:rows) for(String field:List.of("tool_counts","tencent_api_counts")) if(row.get(field) instanceof String json) row.put(field,object(json));
        return new PageVO<>(rows,total,page,size);
    }
    public Map<String,Object> statistics(Timestamp from,Timestamp to,String user,String model,String group) {
        String where="created_at>=? AND created_at<? AND (?='' OR user_id=?) AND (?='' OR model=?)";
        Object[] args={from,to,user,user,model,model};
        var summary=new LinkedHashMap<>(one("SELECT COUNT(*) AS requests,COUNT(DISTINCT user_id) AS active_users,SUM(status IN ('complete','waiting_input')) AS successes,SUM(status NOT IN ('complete','waiting_input','streaming')) AS failures,SUM(total_token) AS total_token,SUM(model_calls) AS model_calls,SUM(tool_calls) AS tool_calls,SUM(tencent_api_calls) AS tencent_api_calls,COUNT(model_calls) AS calls_reported_requests,SUM(usage_status='reported') AS reported_requests,AVG(IF(finished_at IS NOT NULL,duration_ms,NULL)) AS avg_duration_ms,AVG(first_token_ms) AS avg_first_token_ms FROM chat_request WHERE "+where,args));
        summary.put("users",count("SELECT COUNT(*) FROM app_user WHERE merged_into IS NULL"));summary.put("new_users",count("SELECT COUNT(*) FROM app_user WHERE merged_into IS NULL AND created_at>=? AND created_at<?",from,to));summary.put("conversations",count("SELECT COUNT(*) FROM chat_conversation WHERE created_at>=? AND created_at<?",from,to));
        String bucket=switch(group) { case "user"->"user_id";case "model"->"COALESCE(model,'未报告')";default->"DATE(CONVERT_TZ(created_at,'+00:00','+08:00'))"; };
        var rows=list("SELECT "+bucket+" AS bucket,COUNT(*) AS requests,SUM(status IN ('complete','waiting_input')) AS successes,SUM(total_token) AS total_token,SUM(model_calls) AS model_calls,SUM(tool_calls) AS tool_calls,SUM(tencent_api_calls) AS tencent_api_calls,COUNT(model_calls) AS calls_reported_requests,SUM(usage_status='reported') AS reported_requests FROM chat_request WHERE "+where+" GROUP BY "+bucket+" ORDER BY bucket LIMIT 1000",args);
        for(String field:List.of("tool_counts","tencent_api_counts")) {
            var combined=breakdowns(field,"'all'",where,args);
            summary.put(field,((Number)summary.get("calls_reported_requests")).longValue()==0?null:combined.getOrDefault("all",Map.of()));
            var grouped=breakdowns(field,bucket,where,args);
            for(var row:rows) row.put(field,((Number)row.get("calls_reported_requests")).longValue()==0?null:grouped.getOrDefault(String.valueOf(row.get("bucket")),Map.of()));
        }
        return Map.of("summary",summary,"items",rows);
    }
    public List<Map<String,Object>> pendingUsage() { return list("SELECT id FROM chat_request WHERE usage_status='pending' ORDER BY created_at LIMIT 500"); }
    private Map<String,Map<String,Object>> breakdowns(String field,String bucket,String where,Object[] args) {
        if(!Set.of("tool_counts","tencent_api_counts").contains(field)) throw new IllegalArgumentException("Invalid breakdown field");
        var result=new LinkedHashMap<String,Map<String,Object>>();
        for(var row:list("SELECT "+bucket+" AS bucket,jt.name,SUM(CAST(JSON_UNQUOTE(JSON_EXTRACT(r."+field+",CONCAT('$.',jt.name))) AS UNSIGNED)) AS calls FROM chat_request r JOIN JSON_TABLE(JSON_KEYS(r."+field+"),'$[*]' COLUMNS(name VARCHAR(100) PATH '$')) jt WHERE "+where+" GROUP BY bucket,jt.name",args))
            result.computeIfAbsent(String.valueOf(row.get("bucket")),key->new LinkedHashMap<>()).put((String)row.get("name"),row.get("calls"));
        return result;
    }
    public void usage(String id,Long tokens,String model,boolean reported,boolean partial,CallUsage calls) {
        update("UPDATE chat_request SET usage_status='reported',total_token=?,model=?,token_reported=?,usage_partial=?,model_calls=?,tool_calls=?,tool_counts=?,tencent_api_calls=?,tencent_api_counts=? WHERE id=? AND usage_status='pending'",tokens,model,reported,partial,calls.modelCalls(),calls.toolCalls(),calls.toolCounts()==null?null:json(calls.toolCounts()),calls.tencentCalls(),calls.tencentCounts()==null?null:json(calls.tencentCounts()),id);
    }
    public void expireUsage() { update("UPDATE chat_request SET usage_status='unreported' WHERE usage_status='pending' AND created_at<CURRENT_TIMESTAMP(3)-INTERVAL 24 HOUR LIMIT 1000"); }
    public int purge(String resource) { return switch(resource) {
        case "turns"->update("DELETE FROM chat_turn WHERE created_at<CURRENT_TIMESTAMP(3)-INTERVAL 90 DAY LIMIT 1000");
        case "requests"->update("DELETE FROM chat_request WHERE created_at<CURRENT_TIMESTAMP(3)-INTERVAL 90 DAY LIMIT 1000");
        case "logs"->update("DELETE FROM audit_log WHERE created_at<CURRENT_TIMESTAMP(3)-INTERVAL 180 DAY LIMIT 1000");
        case "conversations"->update("DELETE FROM chat_conversation WHERE created_at<CURRENT_TIMESTAMP(3)-INTERVAL 90 DAY AND NOT EXISTS(SELECT 1 FROM chat_turn t WHERE t.conversation_id=chat_conversation.id) LIMIT 1000");
        default->0;
    }; }
    public void ping() { count("SELECT 1"); }
}
