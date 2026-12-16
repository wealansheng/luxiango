package com.luxiango.entity;
import com.baomidou.mybatisplus.annotation.*;
import java.time.LocalDateTime;

@TableName("sys_dictionary")
public class DictionaryEntity {
    @TableId(type=IdType.INPUT)
    private String id;
    private String code;
    private String name;
    private LocalDateTime createdAt;
    public String getId() { return id; }
    public void setId(String value) { this.id=value; }
    public String getCode() { return code; }
    public void setCode(String value) { this.code=value; }
    public String getName() { return name; }
    public void setName(String value) { this.name=value; }
    public LocalDateTime getCreatedAt() { return createdAt; }
    public void setCreatedAt(LocalDateTime value) { this.createdAt=value; }
}
