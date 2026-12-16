package com.luxiango.config;
import org.mybatis.spring.annotation.MapperScan;
import org.springframework.context.annotation.Configuration;
import org.apache.ibatis.annotations.Mapper;
@Configuration
@MapperScan(basePackages="com.luxiango.mapper",annotationClass=Mapper.class)
public class MybatisPlusConfig {}
