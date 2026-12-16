package com.luxiango.service.impl;

import com.luxiango.config.ChatProperties;import com.luxiango.common.*;
import com.luxiango.config.PlatformProperties;
import com.luxiango.dto.FilterDTO;
import com.luxiango.mapper.*;
import com.luxiango.service.*;
import com.luxiango.vo.PageVO;
import org.springframework.stereotype.Service;
import org.springframework.core.env.Environment;
import java.net.URI;
import java.net.http.*;
import java.sql.Timestamp;
import java.time.*;
import java.util.*;
import java.util.concurrent.*;

@Service
public class OperationsServiceImpl implements OperationsService {
    private final OperationsMapper mapper;private final Access access;private final Sessions sessions;private final ChatProperties chat;private final PlatformProperties config;
    private final HttpClient client=HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(2)).build();
    private final String usageStoreFingerprint;
    public OperationsServiceImpl(OperationsMapper mapper,Access access,Sessions sessions,ChatProperties chat,PlatformProperties config,Environment environment) {
        this.mapper=mapper;this.access=access;this.sessions=sessions;this.chat=chat;this.config=config;
        this.usageStoreFingerprint=UsageStorage.fingerprint(environment.getProperty("spring.data.redis.host","127.0.0.1"),environment.getProperty("spring.data.redis.port",Integer.class,6379),environment.getProperty("spring.data.redis.database",Integer.class,0),config.redisNamespace);
    }
    private String text(String value) { if(value==null) return "";if(value.length()>200) throw ApiException.bad("筛选条件过长。");return value; }
    private Timestamp[] range(FilterDTO f) {
        try { var today=LocalDate.now(ZoneId.of("Asia/Shanghai"));var from=f.from()==null || f.from().isBlank()?today.minusDays(29):LocalDate.parse(f.from());var to=f.to()==null || f.to().isBlank()?today:LocalDate.parse(f.to());if(to.isBefore(from) || from.plusDays(366).isBefore(to)) throw ApiException.bad("日期范围无效，最多查询 366 天。");return new Timestamp[]{Timestamp.from(from.atStartOfDay(ZoneId.of("Asia/Shanghai")).toInstant()),Timestamp.from(to.plusDays(1).atStartOfDay(ZoneId.of("Asia/Shanghai")).toInstant())}; }
        catch(java.time.format.DateTimeParseException ex) { throw ApiException.bad("日期格式须为 YYYY-MM-DD。"); }
    }
    public PageVO<Map<String,Object>> search(String resource,FilterDTO f) {
        access.require(switch(resource) { case "conversations"->"chat:session:read";case "requests"->"request:read";case "logs"->"audit:read";default->throw ApiException.missing(); });var range=range(f);
        return mapper.search(resource,text(f.q()),text(f.user_id()),text(f.status()),text(f.model()),text(f.category()),range[0],range[1],f.page()==null?1:f.page(),f.size()==null?20:f.size(),access.superAdmin(Access.current().id()) || access.permissions(Access.current().id()).contains("chat:content:read"));
    }
    public Map<String,Object> statistics(FilterDTO f) { var range=range(f);return mapper.statistics(range[0],range[1],text(f.user_id()),text(f.model()),text(f.group_by())); }
    public Map<String,Object> health() {
        var result=new LinkedHashMap<String,Object>();result.put("backend",Map.of("status","ok"));
        try { mapper.ping();result.put("mysql",Map.of("status","ok")); } catch(Exception ex) { result.put("mysql",Map.of("status","unavailable")); }
        try { sessions.redis().opsForValue().get("lx:health:probe");result.put("redis",Map.of("status","ok")); } catch(Exception ex) { result.put("redis",Map.of("status","unavailable")); }
        var agent=probe(chat.agentBaseUrl()+"/health/ready","");var transit=probe(config.chelaileBaseUrl+"/v1/health",config.chelaileApiKey);
        var agentState=new LinkedHashMap<>(agent.join());
        result.put("tencent_map",agentState.remove("tencent_map"));
        if(result.get("tencent_map")==null) result.put("tencent_map",TencentHealth.sanitize(null,!"unavailable".equals(agentState.get("status"))));
        result.put("agent",agentState);result.put("chelaile",transit.join());result.put("wechat",Map.of("configured",!config.wechatAppId.isBlank() && !config.wechatAppSecret.isBlank()));return result;
    }
    private CompletableFuture<Map<String,Object>> probe(String url,String key) {
        var request=HttpRequest.newBuilder(URI.create(url)).timeout(Duration.ofSeconds(3)).GET();if(!key.isBlank()) request.header("X-API-Key",key);
        return client.sendAsync(request.build(),HttpResponse.BodyHandlers.ofString()).<Map<String,Object>>thenApply(response->{
            var value=new LinkedHashMap<String,Object>();value.put("status",response.statusCode()==200?"ok":"not_ready");
            if(response.body().length()<10000) { try {
                var body=mapper.object(response.body());if(body.get("model_configured") instanceof Boolean flag) value.put("model_configured",flag);
                if(url.equals(chat.agentBaseUrl()+"/health/ready")) value.put("tencent_map",TencentHealth.sanitize(body.get("tencent_map"),true));
                if(url.equals(chat.agentBaseUrl()+"/health/ready")) value.put("usage_reporting",UsageStorage.status(body.get("usage_reporting"),usageStoreFingerprint));
            }catch(RuntimeException ignored) { } }
            return value;
        }).exceptionally(ex->Map.of("status","unavailable"));
    }
}
