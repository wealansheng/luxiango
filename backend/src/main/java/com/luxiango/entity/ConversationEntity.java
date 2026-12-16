package com.luxiango.entity;
import com.baomidou.mybatisplus.annotation.*;
import java.time.LocalDateTime;

@TableName("chat_conversation")
public class ConversationEntity {
    @TableId(type=IdType.INPUT)
    private String id;
    private String userId;
    private String title;
    private LocalDateTime createdAt;
    private LocalDateTime updatedAt;
    public String getId() { return id; }
    public void setId(String value) { this.id=value; }
    public String getUserId() { return userId; }
    public void setUserId(String value) { this.userId=value; }
    public String getTitle() { return title; }
    public void setTitle(String value) { this.title=value; }
    public LocalDateTime getCreatedAt() { return createdAt; }
    public void setCreatedAt(LocalDateTime value) { this.createdAt=value; }
    public LocalDateTime getUpdatedAt() { return updatedAt; }
    public void setUpdatedAt(LocalDateTime value) { this.updatedAt=value; }
}
