import test from 'node:test';
import assert from 'node:assert/strict';
import { menuTreeFor, menusFor, menuTrail } from '../src/utils/access';
import { parentOptions, permissionTreeRows } from '../src/utils/menu-management';
import type { Menu, User } from '../src/types/auth';

const directory = (id: string, name: string, parent_id = '', sort_order = 0): Menu => ({ id, name, parent_id, sort_order, kind: 'directory', route: '', component: '' });
const logs: Menu = { id: 'audit:read', name: '登录与操作日志', parent_id: 'custom:nested', sort_order: 2, route: '/logs', component: 'Logs', kind: 'menu' };
const account = (menus: Menu[]): User => ({ id: 'a', username: 'auditor', display_name: '审计', must_change_password: false, super_admin: false, permissions: ['audit:read'], menus });

test('custom directory names, nesting, ordering and breadcrumbs come from server data', () => {
  const user = account([directory('empty', '没有授权页面'), logs, directory('custom:nested', '自定义子目录', 'custom:root'), directory('custom:root', '我的工作台')]);
  const tree = menuTreeFor(user);
  assert.deepEqual(tree.map(node => node.name), ['我的工作台']);
  assert.deepEqual(menuTrail(tree, '/logs').map(node => node.name), ['我的工作台', '自定义子目录', '登录与操作日志']);
  assert.deepEqual(menusFor(user).map(menu => menu.route), ['/logs']);
  assert.deepEqual(menuTrail(tree, '/password'), []);
});

test('disabled or missing ancestors and cycles cannot promote a child to the root', () => {
  const parent = directory('custom:nested', '目录');
  assert.deepEqual(menusFor(account([{ ...parent, enabled: false }, logs])), []);
  assert.deepEqual(menusFor(account([logs])), []);
  assert.deepEqual(menusFor(account([{ ...parent, parent_id: 'cycle' }, directory('cycle', '循环', parent.id), logs])), []);
});

test('unknown components and empty directories are excluded; top-level pages still work', () => {
  const rootLogs = { ...logs, parent_id: '' };
  assert.deepEqual(menusFor(account([directory('folder', '目录'), { ...rootLogs, id: 'bad', component: 'Injected' }, rootLogs])).map(menu => menu.id), [logs.id]);
});

test('a menu move excludes itself and descendants from eligible parents', () => {
  const rows = [directory('root', '根目录'), directory('child', '子目录', 'root'), { ...logs, parent_id: 'child' }];
  assert.deepEqual(parentOptions(rows, 'directory', 'root'), []);
  assert.deepEqual(parentOptions(rows, 'menu', logs.id).map(row => row.path), ['根目录', '根目录 / 子目录']);
  assert.deepEqual(parentOptions(rows, 'button').map(row => row.id), [logs.id]);
});

test('menu management search retains parent context and displays all node types', () => {
  const rows = [directory('root', '目录'), { ...logs, parent_id: 'root' }, { id: 'button', name: '清理日志', kind: 'button', parent_id: logs.id }];
  const tree = permissionTreeRows(rows, '清理');
  assert.equal(tree.length, 1);assert.equal(tree[0]?.id, 'root');
  assert.equal(tree[0]?.children[0]?.children[0]?.id, 'button');
  assert.deepEqual(permissionTreeRows(rows, '不存在'), []);
});
