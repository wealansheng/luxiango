package com.luxiango;

import com.luxiango.config.MaintenanceJobs;
import com.luxiango.mapper.OperationsMapper;
import com.sun.net.httpserver.HttpServer;
import org.junit.jupiter.api.*;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.config.YamlPropertiesFactoryBean;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.web.server.LocalServerPort;
import org.springframework.core.io.ClassPathResource;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import tools.jackson.databind.ObjectMapper;
import java.net.*;
import java.net.http.*;
import java.nio.charset.StandardCharsets;
import java.sql.*;
import java.time.Duration;
import java.util.*;
import java.util.concurrent.*;
import java.util.concurrent.atomic.*;
import static org.junit.jupiter.api.Assertions.*;

/** Real MySQL/Redis tests use an isolated database and serialized-key namespace; never FLUSHDB. */
@SpringBootTest(webEnvironment=SpringBootTest.WebEnvironment.RANDOM_PORT)
@EnabledIfEnvironmentVariable(named="RUN_INFRA_TESTS",matches="true")
@TestInstance(TestInstance.Lifecycle.PER_CLASS)
class PlatformIntegrationTest {
    static final String DATABASE="luxiango_test_"+UUID.randomUUID().toString().replace("-","");
    static final String PREFIX=DATABASE+":";
    static final String INITIAL="Initial-"+UUID.randomUUID(), PASSWORD="Changed-"+UUID.randomUUID();
    static String adminUrl,testUrl,mysqlUser,mysqlPassword;
    static final HttpServer PROVIDER;
    static final AtomicInteger CALLS=new AtomicInteger();
    static final AtomicReference<String> LAST_BODY=new AtomicReference<>("");
    static final AtomicReference<String> USAGE_FINGERPRINT=new AtomicReference<>("mismatched-store");
    static {
        try {
            PROVIDER=HttpServer.create(new InetSocketAddress("127.0.0.1",0),0);
            PROVIDER.setExecutor(Executors.newVirtualThreadPerTaskExecutor());
            PROVIDER.createContext("/health/ready",exchange->{
                byte[] value=("{\"status\":\"ok\",\"model_configured\":true,\"usage_reporting\":{\"status\":\"ok\",\"store_fingerprint\":\""+USAGE_FINGERPRINT.get()+"\"}}").getBytes(StandardCharsets.UTF_8);
                exchange.getResponseHeaders().add("Content-Type","application/json");exchange.sendResponseHeaders(200,value.length);exchange.getResponseBody().write(value);exchange.close();
            });
            PROVIDER.createContext("/internal/v1/chat/stream",exchange->{
                CALLS.incrementAndGet();String body=new String(exchange.getRequestBody().readAllBytes(),StandardCharsets.UTF_8);LAST_BODY.set(body);
                exchange.getResponseHeaders().add("Content-Type","text/event-stream");exchange.sendResponseHeaders(200,0);
                String token="t".repeat(43);
                String event=body.contains("need-input")?"event: answer_delta\ndata: {\"content\":\"请确认起点\"}\n\nevent: input_required\ndata: {\"question\":\"请确认起点\",\"fields\":[\"origin\"],\"resume_token\":\""+token+"\"}\n\nevent: done\ndata: {}\n\n":body.contains("model-failure")?"event: error\ndata: {\"code\":\"MODEL_UNAVAILABLE\",\"message\":\"暂不可用\"}\n\n":"event: answer_delta\ndata: {\"content\":\"测试回复🚍\"}\n\nevent: done\ndata: {}\n\n";
                exchange.getResponseBody().write(event.getBytes(StandardCharsets.UTF_8));exchange.close();
            });
            PROVIDER.createContext("/sns/jscode2session",exchange->{
                String query=exchange.getRequestURI().getQuery();String code=Arrays.stream(query.split("&")).filter(s->s.startsWith("js_code=")).findFirst().orElse("js_code=invalid").substring(8);
                byte[] value=("{\"openid\":\"fixture_"+code+"\",\"session_key\":\"never-public\"}").getBytes(StandardCharsets.UTF_8);exchange.getResponseHeaders().add("Content-Type","application/json");exchange.sendResponseHeaders(200,value.length);exchange.getResponseBody().write(value);exchange.close();
            });
            PROVIDER.createContext("/cgi-bin/stable_token",exchange->{byte[] value="{\"access_token\":\"fixture-access-token\",\"expires_in\":7200}".getBytes(StandardCharsets.UTF_8);exchange.getResponseHeaders().add("Content-Type","application/json");exchange.sendResponseHeaders(200,value.length);exchange.getResponseBody().write(value);exchange.close();});
            PROVIDER.createContext("/wxa/getwxacodeunlimit",exchange->{byte[] png=Base64.getDecoder().decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a8WQAAAAASUVORK5CYII=");exchange.getResponseHeaders().add("Content-Type","image/png");exchange.sendResponseHeaders(200,png.length);exchange.getResponseBody().write(png);exchange.close();});
            PROVIDER.start();
        }catch(Exception ex){throw new ExceptionInInitializerError(ex);}
    }
    static String resolve(Properties p,String path) {
        String value=p.getProperty(path,"");if(value.startsWith("${") && value.endsWith("}")) {
            String[] parts=value.substring(2,value.length()-1).split(":",2);var local=new Properties();
            for(var file:List.of(java.nio.file.Path.of(".env"),java.nio.file.Path.of("backend/.env"))) if(java.nio.file.Files.exists(file)) {
                try(var reader=java.nio.file.Files.newBufferedReader(file,StandardCharsets.UTF_8)) { local.load(reader); }catch(java.io.IOException ex){throw new IllegalStateException("Cannot read local test connection configuration",ex);}
            }
            return System.getenv().getOrDefault(parts[0],local.getProperty(parts[0],parts.length==2?parts[1]:""));
        }return value;
    }
    @DynamicPropertySource static void config(DynamicPropertyRegistry registry) throws Exception {
        var yaml=new YamlPropertiesFactoryBean();yaml.setResources(new ClassPathResource("application.yml"));Properties p=Objects.requireNonNull(yaml.getObject());
        String url=resolve(p,"spring.datasource.url"),authority=url.substring(0,url.indexOf('/',"jdbc:mysql://".length()));String query=url.contains("?")?url.substring(url.indexOf('?')+1):"";
        adminUrl=authority+"/mysql?"+query+"&allowPublicKeyRetrieval=true";testUrl=authority+"/"+DATABASE+"?"+query+"&allowPublicKeyRetrieval=true";
        mysqlUser=resolve(p,"spring.datasource.username");mysqlPassword=resolve(p,"spring.datasource.password");
        try(Connection connection=DriverManager.getConnection(adminUrl,mysqlUser,mysqlPassword);Statement statement=connection.createStatement()){ statement.execute("CREATE DATABASE `"+DATABASE+"` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"); }
        registry.add("spring.datasource.url",()->testUrl);registry.add("spring.datasource.username",()->mysqlUser);registry.add("spring.datasource.password",()->mysqlPassword);
        registry.add("luxiango.platform.redis-namespace",()->PREFIX);registry.add("luxiango.platform.bootstrap-username",()->"testadmin");registry.add("luxiango.platform.bootstrap-password",()->INITIAL);registry.add("luxiango.platform.cookie-secure",()->false);
        registry.add("luxiango.agent-base-url",()->"http://127.0.0.1:"+PROVIDER.getAddress().getPort());registry.add("luxiango.agent-api-token",()->"fixture-internal");
        registry.add("luxiango.platform.wechat-app-id",()->"fixture-app");registry.add("luxiango.platform.wechat-app-secret",()->"fixture-secret");registry.add("luxiango.platform.wechat-base-url",()->"http://127.0.0.1:"+PROVIDER.getAddress().getPort());
    }
    @LocalServerPort int port;
    @Autowired ObjectMapper json;
    @Autowired StringRedisTemplate redis;
    @Autowired MaintenanceJobs jobs;
    @Autowired OperationsMapper operations;
    @Autowired org.springframework.core.env.Environment environment;
    Browser admin;
    record Response(int status,Map<String,Object> data,String text) {}
    class Browser {
        final HttpClient client=HttpClient.newBuilder().cookieHandler(new CookieManager(null,CookiePolicy.ACCEPT_ALL)).build();String csrf="",bearer="";
        Response call(String path,String method,Object body) throws Exception {
            var builder=HttpRequest.newBuilder(URI.create("http://127.0.0.1:"+port+path)).timeout(Duration.ofSeconds(15)).header("Content-Type","application/json");
            if(!bearer.isEmpty()) builder.header("Authorization","Bearer "+bearer);
            if(path.equals("/api/v1/auth/wechat")) builder.header("X-Client-Type","miniapp");
            if(!csrf.isEmpty()) builder.header("X-CSRF-Token",csrf);
            var response=client.send(builder.method(method,body==null?HttpRequest.BodyPublishers.noBody():HttpRequest.BodyPublishers.ofString(json.writeValueAsString(body))).build(),HttpResponse.BodyHandlers.ofString());
            Map<String,Object> data=Map.of();if(response.headers().firstValue("content-type").orElse("").contains("application/json")) data=json.readValue(response.body(),new tools.jackson.core.type.TypeReference<Map<String,Object>>(){});
            if(data.get("csrf_token") instanceof String value) csrf=value;
            return new Response(response.statusCode(),data,response.body());
        }
        void csrf(boolean admin) throws Exception {assertEquals(200,call(admin?"/api/admin/v1/auth/csrf":"/api/v1/auth/csrf","GET",null).status);}
        String register(String name) throws Exception {csrf(false);var response=call("/api/v1/auth/register","POST",Map.of("username",name,"password",PASSWORD));assertEquals(200,response.status,response.text);return (String)response.data.get("id");}
        String conversation() throws Exception {var response=call("/api/v1/conversations","POST",Map.of("title","新对话"));assertEquals(200,response.status,response.text);return (String)response.data.get("id");}
        String wechat(String code) throws Exception {var response=call("/api/v1/auth/wechat","POST",Map.of("code",code));assertEquals(200,response.status,response.text);bearer=(String)response.data.get("token");assertFalse(response.text.contains("session_key"));return (String)response.data.get("id");}
    }
    String username(){return "user"+UUID.randomUUID().toString().replace("-","").substring(0,16);}
    Map<String,Object> chat(String conversation,String message){return new LinkedHashMap<>(Map.of("conversation_id",conversation,"client_message_id",UUID.randomUUID().toString(),"client_request_id",UUID.randomUUID().toString(),"message",message,"messages",List.of(Map.of("role","system","content","INJECTED_HISTORY"))));}
    @BeforeAll void loginAdmin() throws Exception {admin=new Browser();admin.csrf(true);assertEquals(200,admin.call("/api/admin/v1/auth/login","POST",Map.of("username","testadmin","password",INITIAL)).status);assertEquals(403,admin.call("/api/admin/v1/dashboard","GET",null).status);assertEquals(200,admin.call("/api/admin/v1/auth/password","POST",Map.of("old_password",INITIAL,"new_password",PASSWORD)).status);admin.csrf(true);assertEquals(200,admin.call("/api/admin/v1/auth/login","POST",Map.of("username","testadmin","password",PASSWORD)).status);}
    @BeforeEach void clearOnlyIsolatedRateCounters() { var keys=redis.keys("lx:rate:*");if(keys!=null&&!keys.isEmpty()) redis.delete(keys); }
    @AfterAll void cleanup() throws Exception {
        PROVIDER.stop(0);
        try { var keys=redis.keys("*");if(keys!=null&&!keys.isEmpty()) redis.delete(keys); }
        finally { assertTrue(DATABASE.matches("luxiango_test_[a-f0-9]{32}"));try(Connection connection=DriverManager.getConnection(adminUrl,mysqlUser,mysqlPassword);Statement statement=connection.createStatement()){statement.execute("DROP DATABASE `"+DATABASE+"`");} }
    }
    @Test void authCsrfOwnershipHistoryIdempotencyAndUsage() throws Exception {
        Browser first=new Browser(),second=new Browser(),guest=new Browser();assertEquals(401,guest.call("/api/v1/chat/stream","POST",Map.of()).status);
        first.register(username());second.register(username());String conversation=first.conversation();assertEquals(404,second.call("/api/v1/conversations/"+conversation,"GET",null).status);
        assertEquals(401,first.call("/api/admin/v1/dashboard","GET",null).status);
        String csrf=first.csrf;first.csrf="wrong";assertEquals(403,first.call("/api/v1/conversations","POST",Map.of("title","x")).status);first.csrf=csrf;
        var payload=chat(conversation,"hello");int before=CALLS.get();var response=first.call("/api/v1/chat/stream","POST",payload);assertEquals(200,response.status,response.text);assertTrue(response.text.contains("event: done"));assertFalse(LAST_BODY.get().contains("INJECTED_HISTORY"));
        assertEquals(409,first.call("/api/v1/chat/stream","POST",payload).status);assertEquals(before+1,CALLS.get());
        var record=operations.one("SELECT * FROM chat_request WHERE client_request_id=?",payload.get("client_request_id"));assertEquals("complete",record.get("status"));String id=(String)record.get("id");
        redis.opsForValue().set("lx:usage:"+id,json.writeValueAsString(Map.of("total_token",25,"search_count",2,"model","fixture","token_reported",true,"partial",false)),Duration.ofHours(1));jobs.usage();jobs.usage();assertEquals(25,((Number)operations.one("SELECT total_token FROM chat_request WHERE id=?",id).get("total_token")).intValue());
        assertEquals(200,first.call("/api/v1/conversations/"+conversation,"DELETE",null).status);assertEquals(0,operations.count("SELECT COUNT(*) FROM chat_turn WHERE conversation_id=?",conversation));assertEquals(1,operations.count("SELECT COUNT(*) FROM chat_request WHERE id=?",id));
    }
    @Test void wechatQrTicketRequiresBrowserAndExplicitMiniappConfirmation() throws Exception {
        Browser site=new Browser(),other=new Browser(),mini=new Browser();site.csrf(false);other.csrf(false);String user=mini.wechat("qr"+username());
        var created=site.call("/api/v1/auth/qr","POST",Map.of());assertEquals(200,created.status,created.text);String ticket=(String)created.data.get("ticket");assertEquals(32,ticket.length());
        assertEquals("pending",site.call("/api/v1/auth/qr/poll","POST",Map.of("ticket",ticket)).data.get("state"));
        assertEquals(403,other.call("/api/v1/auth/qr/poll","POST",Map.of("ticket",ticket)).status);
        assertEquals(401,site.call("/api/v1/auth/qr/confirm","POST",Map.of("ticket",ticket,"openid",user)).status);
        assertEquals(200,mini.call("/api/v1/auth/qr/scan","POST",Map.of("ticket",ticket)).status);assertEquals(200,mini.call("/api/v1/auth/qr/confirm","POST",Map.of("ticket",ticket)).status);
        var consumed=site.call("/api/v1/auth/qr/poll","POST",Map.of("ticket",ticket));assertEquals("confirmed",consumed.data.get("state"));
        site.csrf=(String)((Map<?,?>)consumed.data.get("user")).get("csrf_token");
        assertEquals(user,site.call("/api/v1/auth/me","GET",null).data.get("id"));assertEquals("consumed",site.call("/api/v1/auth/qr/poll","POST",Map.of("ticket",ticket)).data.get("state"));
        var again=site.call("/api/v1/auth/qr","POST",Map.of());String expired=(String)again.data.get("ticket");redis.delete("lx:qr:"+expired);assertEquals("expired",site.call("/api/v1/auth/qr/poll","POST",Map.of("ticket",expired)).data.get("state"));
    }
    @Test void bindingMergesHistoryAndRevokesBothOldIdentities() throws Exception {
        Browser site=new Browser(),mini=new Browser();String name=username(),target=site.register(name),source=mini.wechat("bind"+username());site.conversation();mini.conversation();String old=mini.bearer;
        var bound=mini.call("/api/v1/auth/bind","POST",Map.of("username",name,"password",PASSWORD));assertEquals(200,bound.status,bound.text);assertEquals(target,bound.data.get("id"));assertEquals(401,site.call("/api/v1/auth/me","GET",null).status);
        assertEquals(401,mini.call("/api/v1/auth/me","GET",null).status);mini.bearer=(String)bound.data.get("token");var history=mini.call("/api/v1/conversations","GET",null);assertEquals(2,((Number)history.data.get("total")).intValue());assertEquals(0,operations.count("SELECT COUNT(*) FROM chat_conversation WHERE user_id=?",source));assertNotEquals(old,mini.bearer);
    }
    @Test void lastSuperAdminGuardRollsBackAndAuditorCannotReadContent() throws Exception {
        var me=admin.call("/api/admin/v1/auth/me","GET",null);String id=(String)me.data.get("id");String role=(String)operations.one("SELECT id FROM sys_role WHERE code='super_admin'").get("id");
        var disabled=admin.call("/api/admin/v1/admins/"+id,"PUT",Map.of("display_name","管理员","enabled",false,"role_ids",List.of(role)));assertEquals(409,disabled.status,disabled.text);assertEquals(200,admin.call("/api/admin/v1/auth/me","GET",null).status);
        String auditorRole=(String)operations.one("SELECT id FROM sys_role WHERE code='auditor'").get("id"),name=username();var added=admin.call("/api/admin/v1/admins","POST",Map.of("username",name,"display_name","审计人员","password",INITIAL,"enabled",true,"role_ids",List.of(auditorRole)));assertEquals(200,added.status,added.text);
        Browser auditor=new Browser();auditor.csrf(true);assertEquals(200,auditor.call("/api/admin/v1/auth/login","POST",Map.of("username",name,"password",INITIAL)).status);assertEquals(200,auditor.call("/api/admin/v1/auth/password","POST",Map.of("old_password",INITIAL,"new_password",PASSWORD)).status);auditor.csrf(true);auditor.call("/api/admin/v1/auth/login","POST",Map.of("username",name,"password",PASSWORD));
        assertEquals(200,auditor.call("/api/admin/v1/logs","GET",null).status);assertEquals(403,auditor.call("/api/admin/v1/conversations/"+UUID.randomUUID(),"GET",null).status);assertEquals(403,auditor.call("/api/admin/v1/users","GET",null).status);
    }
    @Test void pendingInputSecretsStayOutOfMysqlAndRetentionClearsExpiredContent() throws Exception {
        Browser user=new Browser();user.register(username());String conversation=user.conversation();var payload=chat(conversation,"need-input");var response=user.call("/api/v1/chat/stream","POST",payload);assertEquals(200,response.status,response.text);
        var turn=operations.one("SELECT * FROM chat_turn WHERE conversation_id=?",conversation);assertEquals("waiting_input",turn.get("status"));assertFalse(String.valueOf(turn.get("artifacts")).contains("resume_token"));assertTrue(user.call("/api/v1/conversations/"+conversation,"GET",null).text.contains("resume_token"));assertFalse(admin.call("/api/admin/v1/conversations/"+conversation,"GET",null).text.contains("resume_token"));
        operations.update("UPDATE chat_turn SET created_at=CURRENT_TIMESTAMP-INTERVAL 91 DAY WHERE conversation_id=?",conversation);jobs.retention();assertEquals(0,operations.count("SELECT COUNT(*) FROM chat_turn WHERE conversation_id=?",conversation));
    }
    @Test void sessionExpiryDisablePasswordChangeAndExplicitLogoutRevokeAccess() throws Exception {
        Browser user=new Browser();String name=username(),id=user.register(name);
        var cookie=((CookieManager)user.client.cookieHandler().orElseThrow()).getCookieStore().getCookies().stream().filter(c->c.getName().equals("lx_user")).findFirst().orElseThrow();
        String key="lx:auth:user:"+com.luxiango.common.SessionTokens.digest(cookie.getValue());redis.expire(key,Duration.ofMillis(1));Thread.sleep(10);assertEquals(401,user.call("/api/v1/auth/me","GET",null).status);
        assertEquals(200,user.call("/api/v1/auth/login","POST",Map.of("username",name,"password",PASSWORD)).status);
        assertEquals(200,admin.call("/api/admin/v1/users/"+id,"PUT",Map.of("display_name","停用测试","enabled",false)).status);assertEquals(401,user.call("/api/v1/auth/me","GET",null).status);
        admin.call("/api/admin/v1/users/"+id,"PUT",Map.of("display_name","恢复测试","enabled",true));assertEquals(200,user.call("/api/v1/auth/login","POST",Map.of("username",name,"password",PASSWORD)).status);
        assertEquals(200,user.call("/api/v1/auth/password","POST",Map.of("old_password",PASSWORD,"new_password",INITIAL)).status);assertEquals(401,user.call("/api/v1/auth/me","GET",null).status);
        assertEquals(200,user.call("/api/v1/auth/login","POST",Map.of("username",name,"password",INITIAL)).status);assertEquals(200,user.call("/api/v1/auth/logout","POST",Map.of()).status);assertEquals(401,user.call("/api/v1/auth/me","GET",null).status);
    }
    @Test void systemCrudUsesLambdaMappingsAndForcedAdminLogoutInvalidatesOnlyThatSession() throws Exception {
        String code="dict_"+UUID.randomUUID().toString().substring(0,8);var dictionary=admin.call("/api/admin/v1/dictionaries","POST",Map.of("code",code,"name","测试字典"));assertEquals(200,dictionary.status,dictionary.text);String id=(String)dictionary.data.get("id");
        var item=admin.call("/api/admin/v1/dictionaries/"+id+"/items","POST",Map.of("label","启用","value","enabled","enabled",true,"sort_order",1));assertEquals(200,item.status,item.text);assertEquals(1,((Number)admin.call("/api/admin/v1/dictionaries/"+id+"/items","GET",null).data.get("total")).intValue());
        String itemId=(String)item.data.get("id");assertEquals(200,admin.call("/api/admin/v1/dictionaries/"+id+"/items/"+itemId,"PUT",Map.of("label","开启","value","on","enabled",true,"sort_order",2)).status);assertEquals(200,admin.call("/api/admin/v1/dictionaries/"+id,"DELETE",null).status);assertEquals(0,operations.count("SELECT COUNT(*) FROM sys_dictionary_item WHERE id=?",itemId));
        Browser another=new Browser();another.csrf(true);assertEquals(200,another.call("/api/admin/v1/auth/login","POST",Map.of("username","testadmin","password",PASSWORD)).status);
        var loginCookie=((CookieManager)another.client.cookieHandler().orElseThrow()).getCookieStore().getCookies().stream().filter(c->c.getName().equals("lx_admin")).findFirst().orElseThrow();String hash=com.luxiango.common.SessionTokens.digest(loginCookie.getValue());
        assertEquals(200,admin.call("/api/admin/v1/online/"+hash,"DELETE",null).status);assertEquals(401,another.call("/api/admin/v1/auth/me","GET",null).status);assertEquals(200,admin.call("/api/admin/v1/auth/me","GET",null).status);
    }
    @Test void failuresRetryConcurrencyAndMissingUsageAreExplicit() throws Exception {
        Browser user=new Browser();String owner=user.register(username()),conversation=user.conversation();var payload=chat(conversation,"model-failure");
        var response=user.call("/api/v1/chat/stream","POST",payload);assertTrue(response.text.contains("MODEL_UNAVAILABLE"));var first=operations.one("SELECT * FROM chat_request WHERE client_request_id=?",payload.get("client_request_id"));assertEquals("failed",first.get("status"));
        payload.put("client_request_id",UUID.randomUUID().toString());assertEquals(200,user.call("/api/v1/chat/stream","POST",payload).status);assertEquals(1,operations.count("SELECT COUNT(*) FROM chat_turn WHERE conversation_id=?",conversation));assertEquals(2,operations.count("SELECT COUNT(*) FROM chat_request WHERE conversation_id=?",conversation));
        redis.opsForValue().set("lx:chat:lock:"+conversation,"another-active-request",Duration.ofSeconds(30));assertEquals(409,user.call("/api/v1/chat/stream","POST",chat(conversation,"overlap")).status);assertEquals("another-active-request",redis.opsForValue().get("lx:chat:lock:"+conversation));redis.delete("lx:chat:lock:"+conversation);
        String id=(String)first.get("id");redis.opsForValue().set("lx:usage:"+id,json.writeValueAsString(Map.of("total_token",0,"search_count",0,"model","fixture","token_reported",false,"partial",true)),Duration.ofMinutes(1));jobs.usage();var report=operations.one("SELECT * FROM chat_request WHERE id=?",id);assertNull(report.get("total_token"));assertEquals("reported",report.get("usage_status"));
        operations.update("UPDATE chat_request SET created_at=CURRENT_TIMESTAMP-INTERVAL 25 HOUR WHERE user_id=? AND usage_status='pending'",owner);jobs.usage();assertEquals(1,operations.count("SELECT COUNT(*) FROM chat_request WHERE user_id=? AND usage_status='unreported'",owner));
    }
    @Test void serviceStatusReportsStorageMismatchAndRecoversWhenDestinationsMatch() throws Exception {
        try {
            USAGE_FINGERPRINT.set("different-redis-database");
            var mismatch=admin.call("/api/admin/v1/services","GET",null);assertEquals(200,mismatch.status,mismatch.text);
            var agent=(Map<?,?>)mismatch.data.get("agent");assertEquals("configuration_mismatch",((Map<?,?>)agent.get("usage_reporting")).get("status"));
            USAGE_FINGERPRINT.set(com.luxiango.common.UsageStorage.fingerprint(environment.getProperty("spring.data.redis.host","127.0.0.1"),environment.getProperty("spring.data.redis.port",Integer.class,6379),environment.getProperty("spring.data.redis.database",Integer.class,0),PREFIX));
            var matched=admin.call("/api/admin/v1/services","GET",null);assertEquals(200,matched.status,matched.text);
            assertEquals("ok",((Map<?,?>)((Map<?,?>)matched.data.get("agent")).get("usage_reporting")).get("status"));
            assertFalse(matched.text.contains("store_fingerprint"));
        } finally { USAGE_FINGERPRINT.set("mismatched-store"); }
    }
}
