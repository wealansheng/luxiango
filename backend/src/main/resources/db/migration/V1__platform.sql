CREATE TABLE sys_admin (
  id CHAR(36) PRIMARY KEY, username VARCHAR(64) NOT NULL UNIQUE, display_name VARCHAR(80) NOT NULL,
  password_hash VARCHAR(100) NOT NULL, enabled BOOLEAN NOT NULL DEFAULT TRUE,
  must_change_password BOOLEAN NOT NULL DEFAULT TRUE, auth_version INT NOT NULL DEFAULT 0,
  created_at TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3), last_login_at TIMESTAMP(3) NULL
);
CREATE TABLE sys_role (
  id CHAR(36) PRIMARY KEY, code VARCHAR(64) NOT NULL UNIQUE, name VARCHAR(80) NOT NULL,
  enabled BOOLEAN NOT NULL DEFAULT TRUE, built_in BOOLEAN NOT NULL DEFAULT FALSE,
  created_at TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3)
);
CREATE TABLE sys_permission (
  id VARCHAR(100) PRIMARY KEY, name VARCHAR(80) NOT NULL, kind VARCHAR(20) NOT NULL,
  route VARCHAR(100) NOT NULL DEFAULT '', component VARCHAR(64) NOT NULL DEFAULT '',
  parent_id VARCHAR(100) NOT NULL DEFAULT '', sort_order INT NOT NULL DEFAULT 0,
  enabled BOOLEAN NOT NULL DEFAULT TRUE, created_at TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3)
);
CREATE TABLE sys_admin_role (
  admin_id CHAR(36) NOT NULL, role_id CHAR(36) NOT NULL, PRIMARY KEY(admin_id, role_id),
  FOREIGN KEY(admin_id) REFERENCES sys_admin(id) ON DELETE CASCADE,
  FOREIGN KEY(role_id) REFERENCES sys_role(id) ON DELETE CASCADE
);
CREATE TABLE sys_role_permission (
  role_id CHAR(36) NOT NULL, permission_id VARCHAR(100) NOT NULL, PRIMARY KEY(role_id, permission_id),
  FOREIGN KEY(role_id) REFERENCES sys_role(id) ON DELETE CASCADE,
  FOREIGN KEY(permission_id) REFERENCES sys_permission(id) ON DELETE CASCADE
);
CREATE TABLE sys_dictionary (
  id CHAR(36) PRIMARY KEY, code VARCHAR(64) NOT NULL UNIQUE, name VARCHAR(80) NOT NULL,
  created_at TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3)
);
CREATE TABLE sys_dictionary_item (
  id CHAR(36) PRIMARY KEY, dictionary_id CHAR(36) NOT NULL, label VARCHAR(100) NOT NULL,
  value VARCHAR(100) NOT NULL, sort_order INT NOT NULL DEFAULT 0, enabled BOOLEAN NOT NULL DEFAULT TRUE,
  created_at TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  UNIQUE(dictionary_id,value), FOREIGN KEY(dictionary_id) REFERENCES sys_dictionary(id) ON DELETE CASCADE
);
CREATE TABLE app_user (
  id CHAR(36) PRIMARY KEY, username VARCHAR(64) UNIQUE, display_name VARCHAR(80) NOT NULL,
  password_hash VARCHAR(100), enabled BOOLEAN NOT NULL DEFAULT TRUE,
  must_change_password BOOLEAN NOT NULL DEFAULT FALSE, auth_version INT NOT NULL DEFAULT 0,
  merged_into CHAR(36), created_at TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3), last_login_at TIMESTAMP(3) NULL
);
CREATE TABLE app_identity (
  id CHAR(36) PRIMARY KEY, user_id CHAR(36) NOT NULL, provider VARCHAR(20) NOT NULL,
  subject VARCHAR(160) NOT NULL, created_at TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  UNIQUE(provider,subject), UNIQUE(user_id,provider), FOREIGN KEY(user_id) REFERENCES app_user(id)
);
CREATE TABLE chat_conversation (
  id CHAR(36) PRIMARY KEY, user_id CHAR(36) NOT NULL, title VARCHAR(100) NOT NULL DEFAULT '新对话',
  created_at TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  updated_at TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  FOREIGN KEY(user_id) REFERENCES app_user(id), INDEX ix_conversation_user(user_id,updated_at)
);
CREATE TABLE chat_turn (
  id CHAR(36) PRIMARY KEY, sequence_no BIGINT NOT NULL AUTO_INCREMENT UNIQUE, conversation_id CHAR(36) NOT NULL, client_message_id CHAR(36) NOT NULL,
  user_text MEDIUMTEXT NOT NULL, assistant_text MEDIUMTEXT NOT NULL,
  status VARCHAR(30) NOT NULL DEFAULT 'streaming', error_code VARCHAR(64) NOT NULL DEFAULT '',
  error_message VARCHAR(255) NOT NULL DEFAULT '', artifacts JSON NOT NULL,
  human_submission JSON, last_request_id CHAR(36) NOT NULL,
  created_at TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  UNIQUE(conversation_id,client_message_id),
  FOREIGN KEY(conversation_id) REFERENCES chat_conversation(id) ON DELETE CASCADE,
  INDEX ix_turn_conversation(conversation_id,created_at), INDEX ix_turn_retention(created_at)
);
CREATE TABLE chat_request (
  id CHAR(36) PRIMARY KEY, client_request_id CHAR(36) NOT NULL, user_id CHAR(36) NOT NULL,
  conversation_id CHAR(36) NOT NULL, turn_id CHAR(36) NOT NULL,
  status VARCHAR(30) NOT NULL DEFAULT 'streaming', error_code VARCHAR(64) NOT NULL DEFAULT '',
  failure_stage VARCHAR(30) NOT NULL DEFAULT '', duration_ms BIGINT NOT NULL DEFAULT 0,
  first_token_ms BIGINT NULL, usage_status VARCHAR(20) NOT NULL DEFAULT 'pending',
  total_token BIGINT NULL, search_count INT NULL, model VARCHAR(120) NULL,
  token_reported BOOLEAN NULL, usage_partial BOOLEAN NULL,
  created_at TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3), finished_at TIMESTAMP(3) NULL,
  UNIQUE(user_id,client_request_id), INDEX ix_request_created(created_at),
  INDEX ix_request_user(user_id,created_at), INDEX ix_request_usage(usage_status,created_at),
  INDEX ix_request_conversation(conversation_id)
);
CREATE TABLE audit_log (
  id CHAR(36) PRIMARY KEY, category VARCHAR(20) NOT NULL, realm VARCHAR(10) NOT NULL,
  actor_id CHAR(36), actor_name VARCHAR(80) NOT NULL DEFAULT '', action VARCHAR(100) NOT NULL,
  target_id VARCHAR(100) NOT NULL DEFAULT '', success BOOLEAN NOT NULL,
  ip VARCHAR(64) NOT NULL DEFAULT '', request_id CHAR(36) NOT NULL,
  created_at TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  INDEX ix_audit_created(created_at), INDEX ix_audit_category(category,created_at)
);
INSERT INTO sys_role(id,code,name,built_in) VALUES
('00000000-0000-0000-0000-000000000001','super_admin','超级管理员',TRUE),
('00000000-0000-0000-0000-000000000002','operator','运营人员',TRUE),
('00000000-0000-0000-0000-000000000003','auditor','审计人员',TRUE);
INSERT INTO sys_permission(id,name,kind,route,component,parent_id,sort_order) VALUES
('dashboard:view','运营概览','menu','/dashboard','Dashboard','',0),
('sys:admin:read','管理员管理','menu','/admins','Admins','',1),
('sys:admin:write','管理管理员','button','','','sys:admin:read',2),
('sys:role:read','角色管理','menu','/roles','Roles','',3),
('sys:role:write','管理角色','button','','','sys:role:read',4),
('sys:permission:read','菜单权限','menu','/permissions','Permissions','',5),
('sys:permission:write','管理菜单权限','button','','','sys:permission:read',6),
('sys:dict:read','字典管理','menu','/dictionaries','Dictionaries','',7),
('sys:dict:write','管理字典','button','','','sys:dict:read',8),
('app:user:read','用户管理','menu','/users','Users','',9),
('app:user:write','管理用户','button','','','app:user:read',10),
('chat:session:read','会话记录','menu','/conversations','Conversations','',11),
('chat:content:read','查看聊天正文','button','','','chat:session:read',12),
('chat:session:delete','删除会话','button','','','chat:session:read',13),
('usage:read','用量统计','menu','/usage','Usage','',14),
('request:read','请求明细','menu','/requests','Requests','',15),
('audit:read','审计日志','menu','/logs','Logs','',16),
('online:read','在线管理员','menu','/online','Online','',17),
('online:kick','强制下线','button','','','online:read',18),
('service:read','服务状态','menu','/services','Services','',19);
INSERT INTO sys_role_permission SELECT '00000000-0000-0000-0000-000000000001',id FROM sys_permission;
INSERT INTO sys_role_permission SELECT '00000000-0000-0000-0000-000000000002',id FROM sys_permission
WHERE id IN ('dashboard:view','app:user:read','chat:session:read','chat:content:read','usage:read','request:read','service:read');
INSERT INTO sys_role_permission SELECT '00000000-0000-0000-0000-000000000003',id FROM sys_permission
WHERE id IN ('dashboard:view','usage:read','audit:read','service:read');
