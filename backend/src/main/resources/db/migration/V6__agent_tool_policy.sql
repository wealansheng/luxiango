CREATE TABLE agent_tool_policy (
    id INT PRIMARY KEY,
    revision BIGINT NOT NULL DEFAULT 0,
    config JSON NOT NULL,
    updated_by VARCHAR(80) NOT NULL DEFAULT '',
    updated_at TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3)
);
INSERT INTO agent_tool_policy(id, config) VALUES (1, JSON_OBJECT());

INSERT INTO sys_permission(id,name,kind,route,component,parent_id,sort_order,icon) VALUES
('service:manage:read','服务管理','menu','/service-management','ServiceManagement','nav:monitor',20,'Setting'),
('service:manage:write','配置 Agent 工具','button','','','service:manage:read',21,'');
INSERT INTO sys_role_permission(role_id,permission_id) VALUES
('00000000-0000-0000-0000-000000000001','service:manage:read'),
('00000000-0000-0000-0000-000000000001','service:manage:write');
