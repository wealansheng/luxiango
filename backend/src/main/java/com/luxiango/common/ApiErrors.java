package com.luxiango.common;


import jakarta.servlet.http.HttpServletRequest;
import org.springframework.dao.DataAccessException;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.data.redis.RedisConnectionFailureException;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;
import java.util.Map;

@RestControllerAdvice
public class ApiErrors {
    @ExceptionHandler(ApiException.class)
    ResponseEntity<?> business(ApiException ex, HttpServletRequest request) { return error(ex.status, ex.code, ex.getMessage(), request); }
    @ExceptionHandler(DuplicateKeyException.class)
    ResponseEntity<?> duplicate(HttpServletRequest request) { return error(409, "CONFLICT", "记录已存在或请求已提交。", request); }
    @ExceptionHandler({DataAccessException.class, RedisConnectionFailureException.class})
    ResponseEntity<?> infrastructure(HttpServletRequest request) { return error(503, "STORAGE_UNAVAILABLE", "存储服务暂时不可用，请稍后重试。", request); }
    @ExceptionHandler({org.springframework.http.converter.HttpMessageNotReadableException.class,
            org.springframework.web.method.annotation.MethodArgumentTypeMismatchException.class})
    ResponseEntity<?> invalid(HttpServletRequest request) { return error(400, "INVALID_REQUEST", "请求格式无效。", request); }
    private ResponseEntity<?> error(int status, String code, String message, HttpServletRequest request) {
        return ResponseEntity.status(status).body(Map.of("code", code, "message", message, "request_id", String.valueOf(request.getAttribute("request_id"))));
    }
}
