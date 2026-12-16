package com.luxiango.entity;
import com.baomidou.mybatisplus.annotation.*;
import java.time.LocalDateTime;

@TableName("sys_permission")
public class PermissionEntity {
    @TableId(type=IdType.INPUT)
    private String id;
    private String name;
    private String kind;
    private String route;
    private String component;
    private String icon;
    private String parentId;
    private Integer sortOrder;
    private Boolean enabled;
    private LocalDateTime createdAt;
    public String getId() { return id; }
    public void setId(String value) { this.id=value; }
    public String getName() { return name; }
    public void setName(String value) { this.name=value; }
    public String getKind() { return kind; }
    public void setKind(String value) { this.kind=value; }
    public String getRoute() { return route; }
    public void setRoute(String value) { this.route=value; }
    public String getComponent() { return component; }
    public void setComponent(String value) { this.component=value; }
    public String getIcon() { return icon; }
    public void setIcon(String value) { this.icon=value; }
    public String getParentId() { return parentId; }
    public void setParentId(String value) { this.parentId=value; }
    public Integer getSortOrder() { return sortOrder; }
    public void setSortOrder(Integer value) { this.sortOrder=value; }
    public Boolean getEnabled() { return enabled; }
    public void setEnabled(Boolean value) { this.enabled=value; }
    public LocalDateTime getCreatedAt() { return createdAt; }
    public void setCreatedAt(LocalDateTime value) { this.createdAt=value; }
}
