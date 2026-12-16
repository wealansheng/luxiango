package com.luxiango.service.impl;
import com.luxiango.config.ChatProperties;
import com.luxiango.mapper.OperationsMapper;
import com.luxiango.service.*;
import org.springframework.stereotype.Service;
@Service
public class HealthServiceImpl implements HealthService {
    private final ChatProperties chat;private final OperationsMapper mapper;private final Sessions sessions;
    public HealthServiceImpl(ChatProperties chat,OperationsMapper mapper,Sessions sessions) { this.chat=chat;this.mapper=mapper;this.sessions=sessions; }
    public boolean ready() { if(!chat.ready()) return false;try {mapper.ping();sessions.redis().opsForValue().get("lx:health:probe");return true;}catch(RuntimeException ex){return false;} }
}
