import { Folder, Setting, TrendCharts, DocumentChecked, Monitor, Grid, User, ChatDotRound, DataAnalysis, Document, Menu as MenuIcon, Lock } from '@element-plus/icons-vue';
import type { Menu } from '../types/auth';

export const menuIcons = { Folder, Setting, TrendCharts, DocumentChecked, Monitor, Grid, User, ChatDotRound, DataAnalysis, Document, Menu: MenuIcon, Lock };
export const iconOptions = [
  { value: 'Folder', label: '文件夹' }, { value: 'Setting', label: '系统设置' },
  { value: 'TrendCharts', label: '运营趋势' }, { value: 'DocumentChecked', label: '审计核查' },
  { value: 'Monitor', label: '运行监控' }, { value: 'Grid', label: '概览' },
  { value: 'User', label: '用户' }, { value: 'ChatDotRound', label: '会话' },
  { value: 'DataAnalysis', label: '数据统计' }, { value: 'Document', label: '文档记录' },
  { value: 'Menu', label: '菜单' }, { value: 'Lock', label: '权限安全' },
];
const pageDefaults: Record<string, string> = { Dashboard: 'Grid', Admins: 'User', Roles: 'Lock', Permissions: 'Menu', Dictionaries: 'Document', Users: 'User', Conversations: 'ChatDotRound', Usage: 'DataAnalysis', Requests: 'Document', Logs: 'DocumentChecked', Online: 'User', Services: 'Monitor' };
export function iconLabel(name?: string) { return iconOptions.find(option => option.value === name)?.label || '默认图标'; }
export function menuIcon(menu: Pick<Menu, 'id' | 'kind' | 'component' | 'icon'>) {
  const fallback = menu.kind === 'directory' ? 'Folder' : pageDefaults[menu.component] || 'Document';
  const name = menu.icon && Object.hasOwn(menuIcons, menu.icon) ? menu.icon : fallback;
  return menuIcons[name as keyof typeof menuIcons];
}
