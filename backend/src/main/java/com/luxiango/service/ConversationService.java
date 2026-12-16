package com.luxiango.service;
import com.luxiango.dto.*;
import com.luxiango.vo.*;
import java.util.*;
public interface ConversationService {
    record Started(String turnId,byte[] agentBody) {}
    PageVO<Map<String,Object>> list(String q,int page,int size);
    IdVO create(ConversationDTO dto);
    ConversationVO detail(String id,boolean admin);
    SuccessVO rename(String id,ConversationDTO dto);
    SuccessVO delete(String id,boolean admin);
    Started begin(ChatStreamDTO dto,String requestId);
    void progress(String turn,String request,String text,Map<String,Object> artifacts);
    void finish(String turn,String request,String text,Map<String,Object> artifacts,String status,String code,String message,long duration,Long firstToken,String stage);
    void savePending(String conversation,String user,Map<String,Object> input);
    void clearPending(String conversation);
}
