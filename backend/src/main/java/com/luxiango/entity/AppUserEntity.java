package com.luxiango.entity;
import com.baomidou.mybatisplus.annotation.*;
import java.time.LocalDateTime;

@TableName("app_user")
public class AppUserEntity {
    @TableId(type=IdType.INPUT)
    private String id;
    private String username;
    private String displayName;
    private String passwordHash;
    private Boolean enabled;
    private Boolean mustChangePassword;
    private Integer authVersion;
    private String mergedInto;
    private LocalDateTime createdAt;
    private LocalDateTime lastLoginAt;
    public String getId() { return id; }
    public void setId(String value) { this.id=value; }
    public String getUsername() { return username; }
    public void setUsername(String value) { this.username=value; }
    public String getDisplayName() { return displayName; }
    public void setDisplayName(String value) { this.displayName=value; }
    public String getPasswordHash() { return passwordHash; }
    public void setPasswordHash(String value) { this.passwordHash=value; }
    public Boolean getEnabled() { return enabled; }
    public void setEnabled(Boolean value) { this.enabled=value; }
    public Boolean getMustChangePassword() { return mustChangePassword; }
    public void setMustChangePassword(Boolean value) { this.mustChangePassword=value; }
    public Integer getAuthVersion() { return authVersion; }
    public void setAuthVersion(Integer value) { this.authVersion=value; }
    public String getMergedInto() { return mergedInto; }
    public void setMergedInto(String value) { this.mergedInto=value; }
    public LocalDateTime getCreatedAt() { return createdAt; }
    public void setCreatedAt(LocalDateTime value) { this.createdAt=value; }
    public LocalDateTime getLastLoginAt() { return lastLoginAt; }
    public void setLastLoginAt(LocalDateTime value) { this.lastLoginAt=value; }
}
