package com.luxiango.entity;
import com.baomidou.mybatisplus.annotation.*;
import java.time.LocalDateTime;

@TableName("sys_dictionary_item")
public class DictionaryItemEntity {
    @TableId(type=IdType.INPUT)
    private String id;
    private String dictionaryId;
    private String label;
    private String value;
    private Integer sortOrder;
    private Boolean enabled;
    private LocalDateTime createdAt;
    public String getId() { return id; }
    public void setId(String value) { this.id=value; }
    public String getDictionaryId() { return dictionaryId; }
    public void setDictionaryId(String value) { this.dictionaryId=value; }
    public String getLabel() { return label; }
    public void setLabel(String value) { this.label=value; }
    public String getValue() { return value; }
    public void setValue(String value) { this.value=value; }
    public Integer getSortOrder() { return sortOrder; }
    public void setSortOrder(Integer value) { this.sortOrder=value; }
    public Boolean getEnabled() { return enabled; }
    public void setEnabled(Boolean value) { this.enabled=value; }
    public LocalDateTime getCreatedAt() { return createdAt; }
    public void setCreatedAt(LocalDateTime value) { this.createdAt=value; }
}
