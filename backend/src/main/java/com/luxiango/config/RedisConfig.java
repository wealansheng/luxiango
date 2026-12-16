package com.luxiango.config;
import org.springframework.context.annotation.*;
import org.springframework.data.redis.connection.RedisConnectionFactory;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.data.redis.serializer.RedisSerializer;
import java.nio.charset.StandardCharsets;

@Configuration
public class RedisConfig {
    @Bean StringRedisTemplate stringRedisTemplate(RedisConnectionFactory factory,PlatformProperties properties) {
        var template=new StringRedisTemplate(factory);
        String prefix=properties.redisNamespace;
        template.setKeySerializer(new RedisSerializer<String>() {
            public byte[] serialize(String value) { return value==null?null:(prefix+value).getBytes(StandardCharsets.UTF_8); }
            public String deserialize(byte[] bytes) { if(bytes==null) return null;String value=new String(bytes,StandardCharsets.UTF_8);if(!value.startsWith(prefix)) throw new IllegalArgumentException("Redis key outside namespace");return value.substring(prefix.length()); }
        });
        return template;
    }
}
