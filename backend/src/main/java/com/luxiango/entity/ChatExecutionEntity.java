package com.luxiango.entity;
import com.baomidou.mybatisplus.annotation.*;
import java.time.LocalDateTime;

@TableName("chat_request")
public class ChatExecutionEntity {
    @TableId(type=IdType.INPUT)
    private String id;
    private String clientRequestId;
    private String userId;
    private String conversationId;
    private String turnId;
    private String status;
    private String errorCode;
    private String failureStage;
    private Long durationMs;
    private Long firstTokenMs;
    private String usageStatus;
    private Long totalToken;
    private Integer searchCount;
    private String model;
    private Boolean tokenReported;
    private Boolean usagePartial;
    private LocalDateTime createdAt;
    private LocalDateTime finishedAt;
    public String getId() { return id; }
    public void setId(String value) { this.id=value; }
    public String getClientRequestId() { return clientRequestId; }
    public void setClientRequestId(String value) { this.clientRequestId=value; }
    public String getUserId() { return userId; }
    public void setUserId(String value) { this.userId=value; }
    public String getConversationId() { return conversationId; }
    public void setConversationId(String value) { this.conversationId=value; }
    public String getTurnId() { return turnId; }
    public void setTurnId(String value) { this.turnId=value; }
    public String getStatus() { return status; }
    public void setStatus(String value) { this.status=value; }
    public String getErrorCode() { return errorCode; }
    public void setErrorCode(String value) { this.errorCode=value; }
    public String getFailureStage() { return failureStage; }
    public void setFailureStage(String value) { this.failureStage=value; }
    public Long getDurationMs() { return durationMs; }
    public void setDurationMs(Long value) { this.durationMs=value; }
    public Long getFirstTokenMs() { return firstTokenMs; }
    public void setFirstTokenMs(Long value) { this.firstTokenMs=value; }
    public String getUsageStatus() { return usageStatus; }
    public void setUsageStatus(String value) { this.usageStatus=value; }
    public Long getTotalToken() { return totalToken; }
    public void setTotalToken(Long value) { this.totalToken=value; }
    public Integer getSearchCount() { return searchCount; }
    public void setSearchCount(Integer value) { this.searchCount=value; }
    public String getModel() { return model; }
    public void setModel(String value) { this.model=value; }
    public Boolean getTokenReported() { return tokenReported; }
    public void setTokenReported(Boolean value) { this.tokenReported=value; }
    public Boolean getUsagePartial() { return usagePartial; }
    public void setUsagePartial(Boolean value) { this.usagePartial=value; }
    public LocalDateTime getCreatedAt() { return createdAt; }
    public void setCreatedAt(LocalDateTime value) { this.createdAt=value; }
    public LocalDateTime getFinishedAt() { return finishedAt; }
    public void setFinishedAt(LocalDateTime value) { this.finishedAt=value; }
}
