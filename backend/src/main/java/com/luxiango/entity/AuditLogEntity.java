package com.luxiango.entity;
import com.baomidou.mybatisplus.annotation.*;
import java.time.LocalDateTime;

@TableName("audit_log")
public class AuditLogEntity {
    @TableId(type=IdType.INPUT)
    private String id;
    private String category;
    private String realm;
    private String actorId;
    private String actorName;
    private String action;
    private String targetId;
    private Boolean success;
    private String ip;
    private String requestId;
    private LocalDateTime createdAt;
    public String getId() { return id; }
    public void setId(String value) { this.id=value; }
    public String getCategory() { return category; }
    public void setCategory(String value) { this.category=value; }
    public String getRealm() { return realm; }
    public void setRealm(String value) { this.realm=value; }
    public String getActorId() { return actorId; }
    public void setActorId(String value) { this.actorId=value; }
    public String getActorName() { return actorName; }
    public void setActorName(String value) { this.actorName=value; }
    public String getAction() { return action; }
    public void setAction(String value) { this.action=value; }
    public String getTargetId() { return targetId; }
    public void setTargetId(String value) { this.targetId=value; }
    public Boolean getSuccess() { return success; }
    public void setSuccess(Boolean value) { this.success=value; }
    public String getIp() { return ip; }
    public void setIp(String value) { this.ip=value; }
    public String getRequestId() { return requestId; }
    public void setRequestId(String value) { this.requestId=value; }
    public LocalDateTime getCreatedAt() { return createdAt; }
    public void setCreatedAt(LocalDateTime value) { this.createdAt=value; }
}
