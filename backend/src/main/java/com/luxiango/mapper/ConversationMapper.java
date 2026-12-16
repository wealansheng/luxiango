package com.luxiango.mapper;
import com.luxiango.common.*;
import com.luxiango.vo.PageVO;

import org.springframework.stereotype.Repository;
import tools.jackson.databind.ObjectMapper;
import java.util.*;
import com.baomidou.mybatisplus.core.toolkit.Wrappers;
import com.luxiango.entity.*;
import com.luxiango.mapper.entity.*;

@Repository
public class ConversationMapper extends Db {
    private final ConversationEntityMapper conversations;private final TurnEntityMapper turnMapper;private final ChatExecutionEntityMapper requests;
    public ConversationMapper(SqlMapper sql,ObjectMapper json,ConversationEntityMapper conversations,TurnEntityMapper turnMapper,ChatExecutionEntityMapper requests) { super(sql,json);this.conversations=conversations;this.turnMapper=turnMapper;this.requests=requests; }
    public Map<String,Object> owned(String id,String user,boolean lock) { var query=Wrappers.<ConversationEntity>lambdaQuery().eq(ConversationEntity::getId,id).eq(ConversationEntity::getUserId,user);if(lock) query.last("FOR UPDATE");var row=conversations.selectOne(query);if(row==null) throw ApiException.missing();return entityMap(row); }
    public void lockUser(String id) { var row=one("SELECT enabled,auth_version FROM app_user WHERE id=? FOR UPDATE",id);if(!flag(row.get("enabled"))) throw ApiException.forbidden(); }
    public void create(String id,String user,String title) { var row=new ConversationEntity();row.setId(id);row.setUserId(user);row.setTitle(title);conversations.insert(row); }
    public PageVO<Map<String,Object>> userList(String user,String q,int page,int size) {
        page=Math.clamp(page,1,100000);size=Math.clamp(size,1,100);
        var rows=list("SELECT * FROM chat_conversation WHERE user_id=? AND title LIKE ? ORDER BY updated_at DESC,id LIMIT ? OFFSET ?",user,"%"+q+"%",size,(page-1)*size);
        return new PageVO<>(rows,count("SELECT COUNT(*) FROM chat_conversation WHERE user_id=? AND title LIKE ?",user,"%"+q+"%"),page,size);
    }
    public void rename(String id,String title) { conversations.update(Wrappers.<ConversationEntity>lambdaUpdate().eq(ConversationEntity::getId,id).set(ConversationEntity::getTitle,title).set(ConversationEntity::getUpdatedAt,java.time.LocalDateTime.now(java.time.ZoneOffset.UTC))); }
    public void touch(String id,String text) { update("UPDATE chat_conversation SET title=IF(title='新对话',?,title),updated_at=CURRENT_TIMESTAMP(3) WHERE id=?",text.substring(0,Math.min(30,text.length())),id); }
    public List<Map<String,Object>> turns(String conversation) { return turnMapper.selectList(Wrappers.<TurnEntity>lambdaQuery().eq(TurnEntity::getConversationId,conversation).orderByAsc(TurnEntity::getSequenceNo)).stream().map(Db::entityMap).toList(); }
    public List<Map<String,Object>> history(String conversation) { return turnMapper.selectList(Wrappers.<TurnEntity>lambdaQuery().select(TurnEntity::getUserText,TurnEntity::getAssistantText).eq(TurnEntity::getConversationId,conversation).in(TurnEntity::getStatus,List.of("complete","waiting_input")).orderByAsc(TurnEntity::getSequenceNo)).stream().map(Db::entityMap).toList(); }
    public List<Map<String,Object>> existingTurn(String conversation,String clientMessage) { return turnMapper.selectList(Wrappers.<TurnEntity>lambdaQuery().eq(TurnEntity::getConversationId,conversation).eq(TurnEntity::getClientMessageId,clientMessage)).stream().map(Db::entityMap).toList(); }
    public boolean lastTurn(String id,String conversation) { return id.equals(one("SELECT id FROM chat_turn WHERE conversation_id=? ORDER BY sequence_no DESC LIMIT 1",conversation).get("id")); }
    public boolean duplicate(String user,String clientRequest) { return requests.exists(Wrappers.<ChatExecutionEntity>lambdaQuery().eq(ChatExecutionEntity::getUserId,user).eq(ChatExecutionEntity::getClientRequestId,clientRequest)); }
    public void insertTurn(String id,String conversation,String clientMessage,String text,String submission,String request) { update("INSERT INTO chat_turn(id,conversation_id,client_message_id,user_text,assistant_text,artifacts,human_submission,last_request_id) VALUES(?,?,?,?,'','{}',?,?)",id,conversation,clientMessage,text,submission,request); }
    public void retryTurn(String id,String request) { update("UPDATE chat_turn SET assistant_text='',artifacts='{}',status='streaming',error_code='',error_message='',last_request_id=? WHERE id=?",request,id); }
    public void insertRequest(String id,String clientRequest,String user,String conversation,String turn) { update("INSERT INTO chat_request(id,client_request_id,user_id,conversation_id,turn_id) VALUES(?,?,?,?,?)",id,clientRequest,user,conversation,turn); }
    public void progress(String turn,String request,String text,String artifacts) { update("UPDATE chat_turn SET assistant_text=?,artifacts=? WHERE id=? AND last_request_id=?",text,artifacts,turn,request); }
    public void finish(String turn,String request,String text,String artifacts,String status,String code,String message,long duration,Long firstToken,String stage) {
        update("UPDATE chat_turn SET assistant_text=?,artifacts=?,status=?,error_code=?,error_message=? WHERE id=? AND last_request_id=?",text,artifacts,status,code,message,turn,request);
        update("UPDATE chat_request SET status=?,error_code=?,failure_stage=?,duration_ms=?,first_token_ms=?,finished_at=CURRENT_TIMESTAMP(3) WHERE id=? AND status='streaming'",status,code,stage,duration,firstToken,request);
    }
    public void delete(String id) { conversations.deleteById(id); }
    public Map<String,Object> adminGet(String id) { var row=conversations.selectById(id);if(row==null) throw ApiException.missing();return entityMap(row); }
    public boolean active(String id) { return requests.exists(Wrappers.<ChatExecutionEntity>lambdaQuery().eq(ChatExecutionEntity::getConversationId,id).eq(ChatExecutionEntity::getStatus,"streaming")); }
    public List<Map<String,Object>> staleExecutions() { return list("SELECT id,conversation_id FROM chat_request WHERE status='streaming' AND created_at<CURRENT_TIMESTAMP(3)-INTERVAL 3 MINUTE LIMIT 500"); }
    public void interruptStale(String id) {
        update("UPDATE chat_turn t JOIN chat_request r ON r.id=t.last_request_id SET t.status='interrupted',t.error_code='PROCESS_INTERRUPTED',t.error_message='服务已重启或执行已中断，请重试。' WHERE r.id=? AND r.status='streaming'",id);
        update("UPDATE chat_request SET status='interrupted',error_code='PROCESS_INTERRUPTED',failure_stage='gateway',duration_ms=TIMESTAMPDIFF(MICROSECOND,created_at,CURRENT_TIMESTAMP(3))/1000,finished_at=CURRENT_TIMESTAMP(3) WHERE id=? AND status='streaming'",id);
    }
}
