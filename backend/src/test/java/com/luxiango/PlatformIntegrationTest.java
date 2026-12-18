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
    static final AtomicReference<String> MAP_HEALTH=new AtomicReference<>("{\"enabled\":true,\"configured\":true,\"status\":\"not_checked\"}");
    static {
        try {
            PROVIDER=HttpServer.create(new InetSocketAddress("127.0.0.1",0),0);
            PROVIDER.setExecutor(Executors.newVirtualThreadPerTaskExecutor());
            PROVIDER.createContext("/health/ready",exchange->{
                byte[] value=("{\"status\":\"ok\",\"model_configured\":true,\"tencent_map\":"+MAP_HEALTH.get()+",\"usage_reporting\":{\"status\":\"ok\",\"store_fingerprint\":\""+USAGE_FINGERPRINT.get()+"\"}}").getBytes(StandardCharsets.UTF_8);
                exchange.getResponseHeaders().add("Content-Type","application/json");exchange.sendResponseHeaders(200,value.length);exchange.getResponseBody().write(value);exchange.close();
            });
            PROVIDER.createContext("/internal/v1/chat/stream",exchange->{
                CALLS.incrementAndGet();String body=new String(exchange.getRequestBody().readAllBytes(),StandardCharsets.UTF_8);LAST_BODY.set(body);
                exchange.getResponseHeaders().add("Content-Type","text/event-stream");exchange.sendResponseHeaders(200,0);
                String token="t".repeat(43);
                String event=body.contains("tool-log")?"event: tool_log\ndata: {\"name\":\"plan_transit_route\",\"args\":\"{}\",\"status\":\"ok\",\"result\":\"ok\",\"error_code\":\"\",\"duration_ms\":12,\"started_at\":\"2026-01-01T00:00:00Z\"}\n\n"+"event: answer_delta\ndata: {\"content\":\"工具已调用\"}\n\nevent: done\ndata: {}\n\n":body.contains("need-input")?"event: answer_delta\ndata: {\"content\":\"请确认起点\"}\n\nevent: input_required\ndata: {\"question\":\"请确认起点\",\"fields\":[\"origin\"],\"resume_token\":\""+token+"\"}\n\nevent: done\ndata: {}\n\n":body.contains("model-failure")?"event: error\ndata: {\"code\":\"MODEL_UNAVAILABLE\",\"message\":\"暂不可用\"}\n\n":"event: answer_delta\ndata: {\"content\":\"测试回复🚍\"}\n\nevent: done\ndata: {}\n\n";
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
    @Autowired com.luxiango.config.RetiredSearchCleanup retiredSearchCleanup;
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
        redis.opsForValue().set("lx:usage:"+id,json.writeValueAsString(Map.of("total_token",25,"model","fixture","token_reported",true,"partial",false)),Duration.ofHours(1));jobs.usage();jobs.usage();assertEquals(25,((Number)operations.one("SELECT total_token FROM chat_request WHERE id=?",id).get("total_token")).intValue());
        for(String endpoint:List.of("dashboard","usage","requests")) { var data=admin.call("/api/admin/v1/"+endpoint,"GET",null);assertEquals(200,data.status,data.text);assertFalse(data.text.contains("search_count")); }
        assertEquals(200,first.call("/api/v1/conversations/"+conversation,"DELETE",null).status);assertEquals(0,operations.count("SELECT COUNT(*) FROM chat_turn WHERE conversation_id=?",conversation));assertEquals(1,operations.count("SELECT COUNT(*) FROM chat_request WHERE id=?",id));
    }
    @Test void callCountsArePersistedSummarizedAndValidatedWithoutInventingLegacyZeros() throws Exception {
        Browser user=new Browser();String owner=user.register(username()),conversation=user.conversation();
        var requests=new ArrayList<String>();
        for(int i=0;i<3;i++) { var payload=chat(conversation,"counts"+i);assertEquals(200,user.call("/api/v1/chat/stream","POST",payload).status);requests.add((String)operations.one("SELECT id FROM chat_request WHERE client_request_id=?",payload.get("client_request_id")).get("id")); }
        var counted=new LinkedHashMap<String,Object>(Map.of("total_token",41,"token_reported",true,"model","fixture","partial",false,"model_calls",3,"tool_calls",2,"tool_counts",Map.of("plan_transit_route",2),"tencent_api_calls",3,"tencent_api_counts",Map.of("place_search",2,"transit",1)));
        redis.opsForValue().set("lx:usage:"+requests.get(0),json.writeValueAsString(counted),Duration.ofHours(1));jobs.usage();jobs.usage();
        redis.opsForValue().set("lx:usage:"+requests.get(1),json.writeValueAsString(Map.of("total_token",3,"token_reported",true,"model","fixture")),Duration.ofHours(1));jobs.usage();
        var legacy=operations.one("SELECT * FROM chat_request WHERE id=?",requests.get(1));assertNull(legacy.get("model_calls"));assertNull(legacy.get("tool_counts"));
        var invalid=new LinkedHashMap<>(counted);invalid.put("tool_calls",5);
        redis.opsForValue().set("lx:usage:"+requests.get(2),json.writeValueAsString(invalid),Duration.ofHours(1));jobs.usage();
        assertEquals("pending",operations.one("SELECT usage_status FROM chat_request WHERE id=?",requests.get(2)).get("usage_status"));
        assertTrue(redis.hasKey("lx:usage:"+requests.get(2)));
        var response=admin.call("/api/admin/v1/requests?user_id="+owner,"GET",null);assertEquals(200,response.status,response.text);
        var rows=(List<?>)response.data.get("items");var countedRow=rows.stream().map(item->(Map<?,?>)item).filter(item->requests.get(0).equals(item.get("id"))).findFirst().orElseThrow();
        assertEquals(3,((Number)countedRow.get("tencent_api_calls")).intValue());assertTrue(countedRow.get("tool_counts") instanceof Map);assertTrue(countedRow.get("tencent_api_counts") instanceof Map);
        for(String endpoint:List.of("dashboard","usage")) {
            var statistics=admin.call("/api/admin/v1/"+endpoint+"?user_id="+owner,"GET",null);assertEquals(200,statistics.status,statistics.text);
            var summary=(Map<?,?>)statistics.data.get("summary");assertEquals(41+3,((Number)summary.get("total_token")).intValue());assertEquals(3,((Number)summary.get("model_calls")).intValue());assertEquals(2,((Number)summary.get("tool_calls")).intValue());assertEquals(3,((Number)summary.get("tencent_api_calls")).intValue());assertEquals(1,((Number)summary.get("calls_reported_requests")).intValue());
            assertEquals(2,((Number)((Map<?,?>)summary.get("tool_counts")).get("plan_transit_route")).intValue());
            assertEquals(1,((Number)((Map<?,?>)summary.get("tencent_api_counts")).get("transit")).intValue());
        }
        redis.delete("lx:usage:"+requests.get(2));
        try {
            MAP_HEALTH.set("{\"enabled\":true,\"configured\":true,\"status\":\"quota_exceeded\",\"key\":\"private-secret\",\"endpoints\":{\"transit\":{\"status\":\"quota_exceeded\",\"provider_code\":121,\"http_status\":200,\"message\":\"private-secret\"}}}");
            var health=admin.call("/api/admin/v1/services","GET",null);assertEquals(200,health.status,health.text);
            assertEquals("quota_exceeded",((Map<?,?>)health.data.get("tencent_map")).get("status"));assertFalse(((Map<?,?>)health.data.get("agent")).containsKey("tencent_map"));assertFalse(health.text.contains("private-secret"));
        } finally { MAP_HEALTH.set("{\"enabled\":true,\"configured\":true,\"status\":\"not_checked\"}"); }
    }
    @Test void toolPolicyIsVersionedProtectedAndForwardedFromStorage() throws Exception {
        String path="/api/admin/v1/service-management";
        var original=operations.one("SELECT config,revision FROM agent_tool_policy WHERE id=1");
        var loaded=admin.call(path,"GET",null);assertEquals(200,loaded.status,loaded.text);
        assertEquals(5,((List<?>)loaded.data.get("catalog")).size());
        var config=com.luxiango.common.ToolPolicy.defaults();
        @SuppressWarnings("unchecked") var tools=(List<Map<String,Object>>)config.get("tools");
        tools.get(0).put("priority",20);tools.get(1).put("priority",10);
        long revision=((Number)loaded.data.get("revision")).longValue();
        try {
            var saved=admin.call(path,"PUT",Map.of("revision",revision,"config",config));assertEquals(200,saved.status,saved.text);
            assertEquals(revision+1,((Number)saved.data.get("revision")).longValue());
            assertEquals(409,admin.call(path,"PUT",Map.of("revision",revision,"config",config)).status);
            tools.get(4).put("enabled",false);
            assertEquals(400,admin.call(path,"PUT",Map.of("revision",revision+1,"config",config)).status);
            tools.get(4).put("enabled",true);
            String csrf=admin.csrf;admin.csrf="invalid";
            try {assertEquals(403,admin.call(path,"PUT",Map.of("revision",revision+1,"config",config)).status);}finally{admin.csrf=csrf;}
            Browser user=new Browser();user.register(username());String conversation=user.conversation();
            var request=chat(conversation,"tool-policy");request.put("tool_policy",Map.of("injected",true));
            assertEquals(200,user.call("/api/v1/chat/stream","POST",request).status);
            var forwarded=json.readTree(LAST_BODY.get()).get("tool_policy");
            assertFalse(forwarded.has("injected"));assertEquals(10,forwarded.get("tools").get(1).get("priority").asInt());
            assertTrue(operations.count("SELECT COUNT(*) FROM audit_log WHERE target_id='service-management' AND action='PUT:save' AND success=TRUE")>0);
        } finally {
            operations.update("UPDATE agent_tool_policy SET config=?,revision=? WHERE id=1",String.valueOf(original.get("config")),original.get("revision"));
        }
    }
    @Test void toolLogsAreRecordedForAdminConversationDetailButHiddenFromOwners() throws Exception {
        Browser user=new Browser();user.register(username());String conversation=user.conversation();
        assertEquals(200,user.call("/api/v1/chat/stream","POST",chat(conversation,"tool-log")).status);
        var adminDetail=admin.call("/api/admin/v1/conversations/"+conversation,"GET",null);assertEquals(200,adminDetail.status,adminDetail.text);
        assertTrue(adminDetail.text.contains("tool_logs"));assertTrue(adminDetail.text.contains("plan_transit_route"));
        var ownerDetail=user.call("/api/v1/conversations/"+conversation,"GET",null);assertEquals(200,ownerDetail.status,ownerDetail.text);
        assertFalse(ownerDetail.text.contains("tool_logs"));assertFalse(ownerDetail.text.contains("plan_transit_route"));
    }
    @Test void removedSearchArtifactsAndRedisCountersAreCleanedWithoutLosingOtherData() throws Exception {
        assertEquals(0,operations.count("SELECT COUNT(*) FROM information_schema.columns WHERE table_schema=? AND table_name='chat_request' AND column_name='search_count'",DATABASE));
        Browser user=new Browser();user.register(username());String conversation=user.conversation();
        assertEquals(200,user.call("/api/v1/chat/stream","POST",chat(conversation,"hello")).status);
        var keep=Map.of("route",Map.of("verified",true),"input_required",Map.of("question","确认地点"));
        var old=new LinkedHashMap<String,Object>(keep);old.put("sources",Map.of("sources",List.of(Map.of("title","retired"))));old.put("status",Map.of("stage","web_search"));
        operations.update("UPDATE chat_turn SET artifacts=? WHERE conversation_id=?",json.writeValueAsString(old),conversation);
        String migration;
        try(var stream=new ClassPathResource("db/migration/V4__remove_web_search.sql").getInputStream()) { migration=new String(stream.readAllBytes(),StandardCharsets.UTF_8).replaceAll("(?m)^--.*$",""); }
        for(String statement:migration.split(";")) if(statement.strip().startsWith("UPDATE")) operations.update(statement);
        assertEquals(keep,operations.object(String.valueOf(operations.one("SELECT artifacts FROM chat_turn WHERE conversation_id=?",conversation).get("artifacts"))));

        String key="lx:usage:retired-"+UUID.randomUUID(),unrelated="session-"+UUID.randomUUID();
        String snapshot=json.writeValueAsString(Map.of("total_token",31,"search_count",4,"token_reported",true,"model","fixture"));
        redis.opsForValue().set(key,snapshot,Duration.ofHours(1));redis.opsForValue().set(unrelated,"session-value",Duration.ofMinutes(5));
        long ttl=redis.getExpire(key,TimeUnit.MILLISECONDS);
        retiredSearchCleanup.cleanup();retiredSearchCleanup.cleanup();
        var cleaned=operations.object(redis.opsForValue().get(key));assertFalse(cleaned.containsKey("search_count"));assertEquals(31,((Number)cleaned.get("total_token")).intValue());assertEquals("fixture",cleaned.get("model"));
        long after=redis.getExpire(key,TimeUnit.MILLISECONDS);assertTrue(after>0 && after<=ttl && after>ttl-10000);assertEquals("session-value",redis.opsForValue().get(unrelated));
        redis.delete(List.of(key,unrelated));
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
        assertEquals(403,auditor.call("/api/admin/v1/service-management","GET",null).status);
        assertEquals(403,auditor.call("/api/admin/v1/service-management","PUT",Map.of("revision",0,"config",com.luxiango.common.ToolPolicy.defaults())).status);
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
        String id=(String)first.get("id");redis.opsForValue().set("lx:usage:"+id,json.writeValueAsString(Map.of("total_token",0,"model","fixture","token_reported",false,"partial",true)),Duration.ofMinutes(1));jobs.usage();var report=operations.one("SELECT * FROM chat_request WHERE id=?",id);assertNull(report.get("total_token"));assertEquals("reported",report.get("usage_status"));
        operations.update("UPDATE chat_request SET created_at=CURRENT_TIMESTAMP-INTERVAL 25 HOUR WHERE user_id=? AND usage_status='pending'",owner);jobs.usage();assertEquals(1,operations.count("SELECT COUNT(*) FROM chat_request WHERE user_id=? AND usage_status='unreported'",owner));
    }
    @Test void editableMenuHierarchyMigratesAndEnforcesAncestorState() throws Exception {
        assertEquals("nav:system",operations.one("SELECT parent_id FROM sys_permission WHERE id='sys:role:read'").get("parent_id"));
        assertEquals("系统概览",operations.one("SELECT name FROM sys_permission WHERE id='dashboard:view'").get("name"));
        String suffix=UUID.randomUUID().toString().replace("-","");String root="test:root:"+suffix,nested="test:child:"+suffix;
        var rootBody=new LinkedHashMap<String,Object>(Map.of("id",root,"name","自定义工作台","kind","directory","icon","TrendCharts","enabled",true,"sort_order",25));
        assertEquals(200,admin.call("/api/admin/v1/permissions","POST",rootBody).status);
        assertEquals(200,admin.call("/api/admin/v1/permissions","POST",Map.of("id",nested,"name","日志中心","kind","directory","parent_id",root,"enabled",true)).status);
        try {
            var invalidIcon=new LinkedHashMap<>(rootBody);invalidIcon.put("icon","https://untrusted.example/icon.svg");
            assertEquals(400,admin.call("/api/admin/v1/permissions/"+root,"PUT",invalidIcon).status);
            var pageBody=Map.of("name","登录与操作日志","kind","menu","component","Logs","parent_id",nested,"enabled",true);
            assertEquals(200,admin.call("/api/admin/v1/permissions/audit:read","PUT",pageBody).status);
            rootBody.put("parent_id",nested);
            assertEquals(400,admin.call("/api/admin/v1/permissions/"+root,"PUT",rootBody).status);
            assertEquals(400,admin.call("/api/admin/v1/permissions/"+root,"DELETE",null).status);
            rootBody.put("parent_id","");

            String name=username(),auditorRole=(String)operations.one("SELECT id FROM sys_role WHERE code='auditor'").get("id");
            assertEquals(200,admin.call("/api/admin/v1/admins","POST",Map.of("username",name,"display_name","目录审计员","password",INITIAL,"enabled",true,"role_ids",List.of(auditorRole))).status);
            Browser auditor=new Browser();auditor.csrf(true);
            assertEquals(200,auditor.call("/api/admin/v1/auth/login","POST",Map.of("username",name,"password",INITIAL)).status);
            assertEquals(200,auditor.call("/api/admin/v1/auth/password","POST",Map.of("old_password",INITIAL,"new_password",PASSWORD)).status);
            auditor.csrf(true);assertEquals(200,auditor.call("/api/admin/v1/auth/login","POST",Map.of("username",name,"password",PASSWORD)).status);
            var me=auditor.call("/api/admin/v1/auth/me","GET",null);
            var menus=(List<?>)me.data.get("menus");
            assertEquals("TrendCharts",menus.stream().map(item->(Map<?,?>)item).filter(item->root.equals(item.get("id"))).findFirst().orElseThrow().get("icon"));
            rootBody.put("icon","Monitor");
            assertEquals(200,admin.call("/api/admin/v1/permissions/"+root,"PUT",rootBody).status);
            var updatedMenus=(List<?>)auditor.call("/api/admin/v1/auth/me","GET",null).data.get("menus");
            assertEquals("Monitor",updatedMenus.stream().map(item->(Map<?,?>)item).filter(item->root.equals(item.get("id"))).findFirst().orElseThrow().get("icon"));
            assertEquals("Monitor",operations.one("SELECT icon FROM sys_permission WHERE id=?",root).get("icon"));
            for(String id:List.of(root,nested,"audit:read")) assertTrue(menus.stream().anyMatch(item->id.equals(((Map<?,?>)item).get("id"))),id);
            assertFalse(menus.stream().anyMatch(item->"sys:role:read".equals(((Map<?,?>)item).get("id"))));
            assertEquals(200,auditor.call("/api/admin/v1/logs","GET",null).status);
            rootBody.put("enabled",false);assertEquals(200,admin.call("/api/admin/v1/permissions/"+root,"PUT",rootBody).status);
            assertEquals(403,auditor.call("/api/admin/v1/logs","GET",null).status);
            assertFalse(((List<?>)auditor.call("/api/admin/v1/auth/me","GET",null).data.get("menus")).stream().anyMatch(item->"audit:read".equals(((Map<?,?>)item).get("id"))));
            rootBody.put("enabled",true);assertEquals(200,admin.call("/api/admin/v1/permissions/"+root,"PUT",rootBody).status);
            assertEquals(200,auditor.call("/api/admin/v1/logs","GET",null).status);
        } finally {
            assertEquals(200,admin.call("/api/admin/v1/permissions/audit:read","PUT",Map.of("name","登录与操作日志","kind","menu","component","Logs","parent_id","nav:audit","enabled",true)).status);
            assertEquals(200,admin.call("/api/admin/v1/permissions/"+nested,"DELETE",null).status);
            assertEquals(200,admin.call("/api/admin/v1/permissions/"+root,"DELETE",null).status);
        }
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
