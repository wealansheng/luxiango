package com.luxiango.config;
import com.luxiango.mapper.*;
import com.luxiango.service.Sessions;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;
import java.util.*;

@Component
public class MaintenanceJobs {
    private final OperationsMapper mapper;private final ConversationMapper conversations;private final Sessions sessions;
    public MaintenanceJobs(OperationsMapper mapper,ConversationMapper conversations,Sessions sessions) { this.mapper=mapper;this.conversations=conversations;this.sessions=sessions; }
    @Scheduled(fixedDelay=5000,initialDelay=5000) public void usage() {
        for(var row:mapper.pendingUsage()) {
            String id=(String)row.get("id"),value=sessions.redis().opsForValue().get("lx:usage:"+id);if(value==null) continue;
            try {
                var report=mapper.object(value);boolean reported=Db.flag(report.get("token_reported"));
                Long tokens=reported && report.get("total_token") instanceof Number n?n.longValue():null;
                int searches=((Number)report.get("search_count")).intValue();String model=String.valueOf(report.getOrDefault("model",""));
                if(tokens!=null && tokens<0 || searches<0 || model.length()>120) continue;
                mapper.usage(id,tokens,searches,model,reported,Db.flag(report.get("partial")));sessions.redis().delete("lx:usage:"+id);
            } catch(IllegalArgumentException|ClassCastException ignored) { /* Invalid internal reports never become fabricated usage. */ }
        }
        mapper.expireUsage();
        for(var execution:conversations.staleExecutions()) if(!Boolean.TRUE.equals(sessions.redis().hasKey("lx:chat:lock:"+execution.get("conversation_id")))) conversations.interruptStale((String)execution.get("id"));
    }
    @Scheduled(cron="0 0 4 * * *",zone="Asia/Shanghai") public void retention() {
        for(String resource:List.of("turns","requests","conversations","logs")) for(int batch=0;batch<1000 && mapper.purge(resource)==1000;batch++) { /* Bounded statements release row locks between batches. */ }
    }
}
