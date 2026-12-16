ALTER TABLE sys_permission ADD COLUMN icon VARCHAR(64) NOT NULL DEFAULT '' AFTER component;

UPDATE sys_permission SET icon='Setting' WHERE id='nav:system';
UPDATE sys_permission SET icon='TrendCharts' WHERE id='nav:operations';
UPDATE sys_permission SET icon='DocumentChecked' WHERE id='nav:audit';
UPDATE sys_permission SET icon='Monitor' WHERE id='nav:monitor';
