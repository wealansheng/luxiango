package com.luxiango.entity;
import com.baomidou.mybatisplus.annotation.*;
import java.time.LocalDateTime;

@TableName("sys_role")
public class RoleEntity {
    @TableId(type=IdType.INPUT)
    private String id;
    private String code;
    private String name;
    private Boolean enabled;
    private Boolean builtIn;
    private LocalDateTime createdAt;
    public String getId() { return id; }
    public void setId(String value) { this.id=value; }
    public String getCode() { return code; }
    public void setCode(String value) { this.code=value; }
    public String getName() { return name; }
    public void setName(String value) { this.name=value; }
    public Boolean getEnabled() { return enabled; }
    public void setEnabled(Boolean value) { this.enabled=value; }
    public Boolean getBuiltIn() { return builtIn; }
    public void setBuiltIn(Boolean value) { this.builtIn=value; }
    public LocalDateTime getCreatedAt() { return createdAt; }
    public void setCreatedAt(LocalDateTime value) { this.createdAt=value; }
}
