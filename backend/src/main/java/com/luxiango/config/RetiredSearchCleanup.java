package com.luxiango.config;

import org.springframework.boot.ApplicationArguments;
import org.springframework.boot.ApplicationRunner;
import org.springframework.data.redis.core.ScanOptions;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.data.redis.core.script.DefaultRedisScript;
import org.springframework.stereotype.Component;
import java.nio.charset.StandardCharsets;
import java.util.List;

/** Startup migration of this deployment's usage snapshots only; auth sessions are untouched. */
@Component
public class RetiredSearchCleanup implements ApplicationRunner {
    private final StringRedisTemplate redis;private final PlatformProperties config;
    public RetiredSearchCleanup(StringRedisTemplate redis,PlatformProperties config) { this.redis=redis;this.config=config; }
    private static final DefaultRedisScript<Long> REMOVE_SEARCH=new DefaultRedisScript<>("""
        local value=redis.call('GET',KEYS[1])
        if not value then return 0 end
        local ok,report=pcall(cjson.decode,value)
        if not ok or type(report)~='table' or report['search_count']==nil then return 0 end
        report['search_count']=nil
        local ttl=redis.call('PTTL',KEYS[1])
        if ttl>0 then redis.call('PSETEX',KEYS[1],ttl,cjson.encode(report))
        elseif ttl==-1 then redis.call('SET',KEYS[1],cjson.encode(report)) end
        return 1
        """,Long.class);
    public void run(ApplicationArguments args) { cleanup(); }
    public void cleanup() {
        String prefix=config.redisNamespace;
        try(var connection=redis.getConnectionFactory().getConnection();
            var cursor=connection.scan(ScanOptions.scanOptions().match(prefix+"lx:usage:*").count(100).build())) {
            while(cursor.hasNext()) {
                String key=new String(cursor.next(),StandardCharsets.UTF_8);
                if(key.startsWith(prefix+"lx:usage:")) redis.execute(REMOVE_SEARCH,List.of(key.substring(prefix.length())));
            }
        }
    }
}
