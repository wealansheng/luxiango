package com.luxiango;

import com.luxiango.common.ApiException;
import com.luxiango.config.PlatformProperties;
import com.luxiango.integration.Wechat;
import com.luxiango.mapper.Db;
import com.luxiango.mapper.SqlMapper;
import com.luxiango.service.Sessions;
import com.sun.net.httpserver.HttpServer;
import org.junit.jupiter.api.*;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.data.redis.core.ValueOperations;
import tools.jackson.databind.ObjectMapper;

import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.util.*;
import java.util.concurrent.atomic.AtomicInteger;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.ArgumentMatchers.*;
import static org.mockito.Mockito.*;

class WechatTest {
    private HttpServer server;
    private final StringRedisTemplate redis=mock(StringRedisTemplate.class);
    @SuppressWarnings("unchecked")
    private final ValueOperations<String,String> values=mock(ValueOperations.class);
    private final Db db=new Db(mock(SqlMapper.class),new ObjectMapper());
    private final PlatformProperties config=new PlatformProperties();
    private final Queue<String> errors=new ArrayDeque<>();
    private final List<Map<String,Object>> tokenRequests=new ArrayList<>(), codeRequests=new ArrayList<>();
    private final AtomicInteger codeCalls=new AtomicInteger();
    private String tokenResponse="{\"access_token\":\"refreshed-token\",\"expires_in\":7200}";
    private static final byte[] PNG=Base64.getDecoder().decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aOioAAAAASUVORK5CYII=");
    private Wechat wechat;

    @BeforeEach void setup() throws Exception {
        config.wechatAppId="private-appid";config.wechatAppSecret="private-secret";
        config.wechatCodeCheckPath=false;config.wechatCodeEnv="trial";
        when(redis.opsForValue()).thenReturn(values);
        when(values.get(anyString())).thenReturn("cached-token");
        Sessions sessions=mock(Sessions.class);when(sessions.redis()).thenReturn(redis);
        server=HttpServer.create(new InetSocketAddress("127.0.0.1",0),0);
        server.createContext("/cgi-bin/stable_token",exchange->{
            tokenRequests.add(db.object(new String(exchange.getRequestBody().readAllBytes(),StandardCharsets.UTF_8)));
            byte[] body=tokenResponse.getBytes(StandardCharsets.UTF_8);
            exchange.getResponseHeaders().set("Content-Type","application/json");
            exchange.sendResponseHeaders(200,body.length);exchange.getResponseBody().write(body);exchange.close();
        });
        server.createContext("/wxa/getwxacodeunlimit",exchange->{
            codeCalls.incrementAndGet();
            codeRequests.add(db.object(new String(exchange.getRequestBody().readAllBytes(),StandardCharsets.UTF_8)));
            String error=errors.poll();byte[] body=error==null?PNG:error.getBytes(StandardCharsets.UTF_8);
            exchange.getResponseHeaders().set("Content-Type",error==null?"image/png":"application/json");
            exchange.sendResponseHeaders(200,body.length);exchange.getResponseBody().write(body);exchange.close();
        });
        server.start();config.wechatBaseUrl="http://127.0.0.1:"+server.getAddress().getPort();
        wechat=new Wechat(config,db,sessions);
    }
    @AfterEach void stop() { if(server!=null) server.stop(0); }

    @ParameterizedTest
    @CsvSource({"85412,主体认证","41030,pages/login/confirm","40164,IP 白名单","48001,接口权限","45009,频率超限","99999,99999"})
    void actionableErrorsPreserveValidTokenAndHideProviderBody(int code,String hint) {
        errors.add("{\"errcode\":"+code+",\"errmsg\":\"private-secret cached-token private-appid rid: private-request-id\"}");
        ApiException failure=assertThrows(ApiException.class,()->wechat.loginCode("ticket"));
        assertEquals("WECHAT_CODE_FAILED",failure.code);assertEquals(502,failure.status);
        assertTrue(failure.getMessage().contains(hint));assertTrue(failure.getMessage().contains(String.valueOf(code)));
        for(String secret:List.of("private-secret","cached-token","private-appid","private-request-id")) assertFalse(failure.getMessage().contains(secret));
        verify(redis,never()).delete(anyString());assertEquals(1,codeCalls.get());assertTrue(tokenRequests.isEmpty());
    }

    @Test void tokenExpiryRefreshesOnceAndPreservesQrParameters() {
        errors.add("{\"errcode\":42001,\"errmsg\":\"expired\"}");
        assertArrayEquals(PNG,wechat.loginCode("0123456789abcdef0123456789abcdef"));
        assertEquals(2,codeCalls.get());assertEquals(1,tokenRequests.size());
        assertEquals(true,tokenRequests.getFirst().get("force_refresh"));
        assertEquals(codeRequests.getFirst(),codeRequests.getLast());
        assertEquals(false,codeRequests.getFirst().get("check_path"));
        assertEquals("trial",codeRequests.getFirst().get("env_version"));
        assertEquals("pages/login/confirm",codeRequests.getFirst().get("page"));
        verify(redis).delete("lx:wechat:access:private-appid");
    }

    @Test void repeatedInvalidTokensDoNotRetryForever() {
        errors.add("{\"errcode\":40001}");errors.add("{\"errcode\":40014}");
        ApiException failure=assertThrows(ApiException.class,()->wechat.loginCode("ticket"));
        assertTrue(failure.getMessage().contains("40014"));assertEquals(2,codeCalls.get());
        assertEquals(1,tokenRequests.size());verify(redis,times(2)).delete(anyString());
    }

    @Test void malformedProviderResponseIsSanitizedWithoutEvictingToken() {
        errors.add("<html>private-secret</html>");
        ApiException failure=assertThrows(ApiException.class,()->wechat.loginCode("ticket"));
        assertTrue(failure.getMessage().contains("无效响应"));assertFalse(failure.getMessage().contains("private-secret"));
        verify(redis,never()).delete(anyString());assertEquals(1,codeCalls.get());
    }

    @Test void initialTokenFailureIdentifiesServerConfiguration() {
        when(values.get(anyString())).thenReturn(null);
        tokenResponse="{\"errcode\":40125,\"errmsg\":\"private-secret\"}";
        ApiException failure=assertThrows(ApiException.class,()->wechat.loginCode("ticket"));
        assertEquals("WECHAT_UNAVAILABLE",failure.code);assertTrue(failure.getMessage().contains("AppSecret"));
        assertTrue(failure.getMessage().contains("40125"));assertFalse(failure.getMessage().contains("private-secret"));
        assertEquals(false,tokenRequests.getFirst().get("force_refresh"));assertEquals(0,codeCalls.get());
    }
}
