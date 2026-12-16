package com.luxiango.entity;
import com.baomidou.mybatisplus.annotation.*;
import java.time.LocalDateTime;

@TableName("chat_turn")
public class TurnEntity {
    @TableId(type=IdType.INPUT)
    private String id;
    private Long sequenceNo;
    private String conversationId;
    private String clientMessageId;
    private String userText;
    private String assistantText;
    private String status;
    private String errorCode;
    private String errorMessage;
    private String artifacts;
    private String humanSubmission;
    private String lastRequestId;
    private LocalDateTime createdAt;
    public String getId() { return id; }
    public void setId(String value) { this.id=value; }
    public Long getSequenceNo() { return sequenceNo; }
    public void setSequenceNo(Long value) { this.sequenceNo=value; }
    public String getConversationId() { return conversationId; }
    public void setConversationId(String value) { this.conversationId=value; }
    public String getClientMessageId() { return clientMessageId; }
    public void setClientMessageId(String value) { this.clientMessageId=value; }
    public String getUserText() { return userText; }
    public void setUserText(String value) { this.userText=value; }
    public String getAssistantText() { return assistantText; }
    public void setAssistantText(String value) { this.assistantText=value; }
    public String getStatus() { return status; }
    public void setStatus(String value) { this.status=value; }
    public String getErrorCode() { return errorCode; }
    public void setErrorCode(String value) { this.errorCode=value; }
    public String getErrorMessage() { return errorMessage; }
    public void setErrorMessage(String value) { this.errorMessage=value; }
    public String getArtifacts() { return artifacts; }
    public void setArtifacts(String value) { this.artifacts=value; }
    public String getHumanSubmission() { return humanSubmission; }
    public void setHumanSubmission(String value) { this.humanSubmission=value; }
    public String getLastRequestId() { return lastRequestId; }
    public void setLastRequestId(String value) { this.lastRequestId=value; }
    public LocalDateTime getCreatedAt() { return createdAt; }
    public void setCreatedAt(LocalDateTime value) { this.createdAt=value; }
}
