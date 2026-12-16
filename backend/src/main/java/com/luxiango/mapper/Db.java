package com.luxiango.mapper;

import com.luxiango.common.*;

import org.springframework.beans.BeanWrapper;
import org.springframework.beans.PropertyAccessorFactory;
import org.springframework.stereotype.Component;
import tools.jackson.databind.ObjectMapper;
import tools.jackson.core.type.TypeReference;
import java.util.*;

/** Parameterized SQL only; identifiers must be fixed server-side constants. */
@Component
public class Db {
    protected final SqlMapper sql;
    private final ObjectMapper mapper;
    public Db(SqlMapper sql, ObjectMapper mapper) { this.sql = sql; this.mapper = mapper; }
    private static Object dateValue(Object value) {
        if(value instanceof java.time.LocalDateTime time) return time.atOffset(java.time.ZoneOffset.UTC).toString();
        if(value instanceof java.sql.Timestamp time) return time.toInstant().toString();
        if(value instanceof java.sql.Date date) return date.toLocalDate().toString();
        return value;
    }
    public List<Map<String,Object>> list(String sql, Object... args) { var rows=this.sql.select(sql,args);rows.forEach(row->row.replaceAll((key,value)->dateValue(value)));return rows; }
    public List<String> strings(String statement,Object... args) { return list(statement,args).stream().map(row->String.valueOf(row.values().iterator().next())).toList(); }
    public static Map<String,Object> entityMap(Object entity) {
        var result=new LinkedHashMap<String,Object>();if(entity==null) return result;
        BeanWrapper bean=PropertyAccessorFactory.forBeanPropertyAccess(entity);
        for(var property:bean.getPropertyDescriptors()) if(!property.getName().equals("class")) { String key=property.getName().replaceAll("([a-z0-9])([A-Z])","$1_$2").toLowerCase(Locale.ROOT);result.put(key,dateValue(bean.getPropertyValue(property.getName()))); }
        return result;
    }
    public Map<String,Object> one(String sql, Object... args) {
        var rows = list(sql, args);
        if (rows.isEmpty()) throw ApiException.missing();
        return rows.getFirst();
    }
    public long count(String sql, Object... args) { return Objects.requireNonNull(this.sql.count(sql,args)); }
    public int update(String sql, Object... args) { return this.sql.execute(sql,args); }
    public Map<String,Object> page(String select, String from, int page, int size, Object... args) {
        page = Math.max(1, page); size = Math.max(1, Math.min(100, size));
        var params = new ArrayList<>(Arrays.asList(args)); params.add(size); params.add((page - 1) * size);
        return Map.of("items", list(select + " " + from + " ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?", params.toArray()),
                "total", count("SELECT COUNT(*) " + from, args), "page", page, "size", size);
    }
    public String json(Object value) { return mapper.writeValueAsString(value); }
    public Map<String,Object> object(String value) {
        return mapper.readValue(value, new TypeReference<Map<String,Object>>() {});
    }
    public static String id() { return UUID.randomUUID().toString(); }
    public static String text(Map<String,Object> body, String key, int min, int max) {
        Object raw = body.get(key);
        if (!(raw instanceof String value) || value.strip().length() < min || value.length() > max) throw ApiException.bad("字段无效：" + key);
        return value.strip();
    }
    public static boolean bool(Map<String,Object> body, String key) {
        if (!(body.get(key) instanceof Boolean value)) throw ApiException.bad("字段无效：" + key);
        return value;
    }
    public static String secret(Map<String,Object> body,String key) {
        if(!(body.get(key) instanceof String value) || value.length()>100 || value.isEmpty()) throw ApiException.bad("字段无效："+key);
        return value;
    }
    public static boolean flag(Object value) { return Boolean.TRUE.equals(value) || (value instanceof Number n && n.intValue() != 0); }
}
