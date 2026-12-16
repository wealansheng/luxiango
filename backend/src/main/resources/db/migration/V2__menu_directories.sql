-- Initial classification only. Administrators can rename, reorder and move these directories.
INSERT INTO sys_permission(id,name,kind,sort_order) VALUES
('nav:system','系统管理','directory',20),
('nav:operations','运营管理','directory',40),
('nav:audit','审计管理','directory',60),
('nav:monitor','运行监控','directory',80);

UPDATE sys_permission SET parent_id='nav:system'
WHERE id IN ('sys:admin:read','sys:role:read','sys:permission:read','sys:dict:read') AND parent_id='';
UPDATE sys_permission SET parent_id='nav:operations'
WHERE id IN ('app:user:read','chat:session:read','usage:read','request:read') AND parent_id='';
UPDATE sys_permission SET parent_id='nav:audit'
WHERE id IN ('audit:read','online:read') AND parent_id='';
UPDATE sys_permission SET parent_id='nav:monitor' WHERE id='service:read' AND parent_id='';

UPDATE sys_permission SET name='系统概览' WHERE id='dashboard:view' AND name='运营概览';
UPDATE sys_permission SET name='菜单管理' WHERE id='sys:permission:read' AND name='菜单权限';
UPDATE sys_permission SET name='请求记录' WHERE id='request:read' AND name='请求明细';
UPDATE sys_permission SET name='登录与操作日志' WHERE id='audit:read' AND name='审计日志';
UPDATE sys_permission SET name='在线会话' WHERE id='online:read' AND name='在线管理员';
