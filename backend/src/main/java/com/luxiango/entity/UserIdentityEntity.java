package com.luxiango.entity;
import com.baomidou.mybatisplus.annotation.*;
import java.time.LocalDateTime;

@TableName("app_identity")
public class UserIdentityEntity {
    @TableId(type=IdType.INPUT)
    private String id;
    private String userId;
    private String provider;
    private String subject;
    private LocalDateTime createdAt;
    public String getId() { return id; }
    public void setId(String value) { this.id=value; }
    public String getUserId() { return userId; }
    public void setUserId(String value) { this.userId=value; }
    public String getProvider() { return provider; }
    public void setProvider(String value) { this.provider=value; }
    public String getSubject() { return subject; }
    public void setSubject(String value) { this.subject=value; }
    public LocalDateTime getCreatedAt() { return createdAt; }
    public void setCreatedAt(LocalDateTime value) { this.createdAt=value; }
}
