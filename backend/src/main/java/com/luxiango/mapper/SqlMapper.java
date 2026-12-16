package com.luxiango.mapper;
import org.apache.ibatis.annotations.*;
import java.util.*;

/** Internal parameterized aggregate/join statements. No endpoint accepts SQL text or identifiers. */
@Mapper
public interface SqlMapper {
    @SelectProvider(type=Statements.class,method="bind") List<Map<String,Object>> select(@Param("sql") String sql,@Param("args") Object... args);
    @SelectProvider(type=Statements.class,method="bind") Long count(@Param("sql") String sql,@Param("args") Object... args);
    @UpdateProvider(type=Statements.class,method="bind") int execute(@Param("sql") String sql,@Param("args") Object... args);
    class Statements {
        public static String bind(Map<String,Object> parameters) {
            String sql=(String)parameters.get("sql");var result=new StringBuilder();int index=0;boolean quoted=false;
            for(int i=0;i<sql.length();i++) { char ch=sql.charAt(i);if(ch=='\'') { if(quoted && i+1<sql.length() && sql.charAt(i+1)=='\'') { result.append("''");i++;continue; }quoted=!quoted; }if(ch=='?' && !quoted) result.append("#{args[").append(index++).append("]}");else result.append(ch); }
            if(index!=((Object[])parameters.get("args")).length) throw new IllegalArgumentException("SQL parameter count mismatch");return result.toString();
        }
    }
}
