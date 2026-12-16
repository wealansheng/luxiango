package com.luxiango.config;

import com.luxiango.common.*;
import com.luxiango.mapper.*;
import com.luxiango.service.*;

import jakarta.servlet.*;
import jakarta.servlet.http.*;
import org.springframework.context.annotation.*;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.config.annotation.web.builders.HttpSecurity;
import org.springframework.security.config.http.SessionCreationPolicy;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.security.crypto.bcrypt.BCryptPasswordEncoder;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.security.web.SecurityFilterChain;
import org.springframework.security.web.authentication.UsernamePasswordAuthenticationFilter;
import org.springframework.web.filter.OncePerRequestFilter;
import org.springframework.web.method.HandlerMethod;
import org.springframework.web.servlet.*;
import org.springframework.web.servlet.config.annotation.*;
import tools.jackson.databind.ObjectMapper;
import java.io.IOException;
import java.util.*;

@Configuration
public class SecurityConfig implements WebMvcConfigurer {
    private final Access access;
    private final Audit audit;
    public SecurityConfig(Access access,Audit audit) { this.access = access;this.audit=audit; }
    @Bean PasswordEncoder passwordEncoder() { return new BCryptPasswordEncoder(12); }
    @Bean org.springframework.security.core.userdetails.UserDetailsService disabledFormUsers() {
        return username -> { throw new org.springframework.security.core.userdetails.UsernameNotFoundException("Use realm-specific login endpoints"); };
    }
    @Bean SecurityFilterChain security(HttpSecurity http, Sessions sessions, ObjectMapper json) throws Exception {
        // Cookie CSRF is checked by the realm-aware filter; bearer sessions never use cookies.
        http.csrf(c -> c.disable()).requestCache(c -> c.disable()).formLogin(c -> c.disable()).httpBasic(c -> c.disable())
                .sessionManagement(c -> c.sessionCreationPolicy(SessionCreationPolicy.STATELESS))
                .authorizeHttpRequests(c -> c.anyRequest().permitAll())
                .addFilterBefore(new ApiFilter(sessions,json), UsernamePasswordAuthenticationFilter.class);
        return http.build();
    }
    @Override public void addInterceptors(InterceptorRegistry registry) {
        registry.addInterceptor(new HandlerInterceptor() {
            @Override public boolean preHandle(HttpServletRequest request, HttpServletResponse response, Object handler) {
                if (handler instanceof HandlerMethod method && request.getRequestURI().startsWith("/api/admin/v1/") && !request.getRequestURI().startsWith("/api/admin/v1/auth/")) {
                    Permission permission=method.getMethodAnnotation(Permission.class);
                    if (permission==null) throw ApiException.forbidden();
                    String code=permission.value();
                    if(code.equals("$system")) code=SystemService.permission(request.getRequestURI().substring("/api/admin/v1/".length()).split("/")[0],!request.getMethod().equals("GET"));
                    try { access.require(code); }
                    catch(ApiException ex) { Identity identity=Access.current();audit.record(request,"operation","admin",identity.id(),identity.name(),request.getMethod()+":"+method.getMethod().getName(),request.getRequestURI().substring("/api/admin/v1/".length()),false);throw ex; }
                }
                return true;
            }
            @Override public void afterCompletion(HttpServletRequest request,HttpServletResponse response,Object handler,Exception ex) {
                if(handler instanceof HandlerMethod method && request.getRequestURI().startsWith("/api/admin/v1/") && !request.getRequestURI().contains("/auth/")) {
                    Identity identity=Access.current();
                    audit.record(request,"operation","admin",identity.id(),identity.name(),request.getMethod()+":"+method.getMethod().getName(),request.getRequestURI().substring("/api/admin/v1/".length()),response.getStatus()<400 && ex==null);
                }
            }
        });
    }
    static class ApiFilter extends OncePerRequestFilter {
        private final Sessions sessions; private final ObjectMapper json;
        ApiFilter(Sessions sessions,ObjectMapper json) { this.sessions=sessions; this.json=json; }
        @Override protected void doFilterInternal(HttpServletRequest request, HttpServletResponse response, FilterChain chain) throws ServletException, IOException {
            String requestId=Db.id(); request.setAttribute("request_id",requestId); response.setHeader("X-Request-ID",requestId);
            response.setHeader("Cache-Control","no-store");
            String path=request.getRequestURI();
            if (!path.startsWith("/api/")) { chain.doFilter(request,response); return; }
            String realm=path.startsWith("/api/admin/")?"admin":"user";
            String authRoot=realm.equals("admin")?"/api/admin/v1/auth/":"/api/v1/auth/";
            boolean publicPath=Set.of(authRoot+"csrf",authRoot+"login").contains(path) || realm.equals("user") &&
                    (Set.of(authRoot+"register",authRoot+"wechat",authRoot+"qr",authRoot+"qr/poll",authRoot+"qr/discard").contains(path) || path.matches("/api/v1/auth/qr/[A-Za-z0-9_-]{32}/image"));
            try {
                boolean nativeLogin=realm.equals("user") && path.equals(authRoot+"wechat") && "miniapp".equals(request.getHeader("X-Client-Type"));
                Identity identity=publicPath?null:sessions.resolve(request,realm);
                if(!publicPath && identity==null) throw new ApiException(401,"UNAUTHORIZED","请先登录。");
                boolean unsafe=!Set.of("GET","HEAD","OPTIONS").contains(request.getMethod());
                if(unsafe && !nativeLogin && request.getHeader("Authorization")==null) sessions.checkCsrf(request,realm);
                if(identity!=null) {
                    if(identity.mustChangePassword() && !Set.of(authRoot+"me",authRoot+"password",authRoot+"logout",authRoot+"csrf").contains(path))
                        throw new ApiException(403,"PASSWORD_CHANGE_REQUIRED","请先修改初始密码。");
                    SecurityContextHolder.getContext().setAuthentication(new UsernamePasswordAuthenticationToken(identity,null,List.of()));
                    if(realm.equals("admin")) sessions.cookie(response,"lx_admin",SessionTokens.cookie(request,"lx_admin"),"admin",java.time.Duration.ofMinutes(30));
                }
                chain.doFilter(request,response);
            } catch(ApiException ex) { error(response,ex.status,ex.code,ex.getMessage(),requestId); }
            catch(org.springframework.dao.DataAccessException ex) { error(response,503,"STORAGE_UNAVAILABLE","存储服务暂时不可用，请稍后重试。",requestId); }
            finally { SecurityContextHolder.clearContext(); }
        }
        private void error(HttpServletResponse response,int status,String code,String message,String id) throws IOException {
            if(response.isCommitted()) return;
            response.resetBuffer(); response.setStatus(status); response.setContentType("application/json;charset=UTF-8");
            response.getWriter().write(json.writeValueAsString(Map.of("code",code,"message",message,"request_id",id)));
        }
    }
}
