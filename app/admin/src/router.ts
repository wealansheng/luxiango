import { createRouter, createWebHistory } from 'vue-router';
import { createPinia } from 'pinia';
import { useAuth } from './store';
import LoginPage from './views/LoginPage.vue';
import SystemPage from './views/SystemPage.vue';
import OperationsPage from './views/OperationsPage.vue';
import PasswordPage from './views/PasswordPage.vue';
import ServiceManagementPage from './views/ServiceManagementPage.vue';
export const pinia = createPinia();
export const router = createRouter({ history: createWebHistory('/admin/'), routes: [
  { path: '/login', component: LoginPage, meta: { title: '管理员登录', public: true } },
  { path: '/password', component: PasswordPage, meta: { title: '修改密码' } },
  { path: '/service-management', component: ServiceManagementPage, meta: { title: '服务管理' } },
  ...[['dashboard', '系统概览'], ['conversations', '会话记录'], ['usage', '用量统计'], ['requests', '请求记录'], ['logs', '登录与操作日志'], ['online', '在线会话'], ['services', '服务状态']].map(([resource, title]) => ({ path: '/' + resource, component: OperationsPage, props: { resource }, meta: { title } })),
  ...[['admins', '管理员管理'], ['roles', '角色管理'], ['permissions', '菜单管理'], ['users', '用户管理'], ['dictionaries', '字典管理']].map(([resource, title]) => ({ path: '/' + resource, component: SystemPage, props: { resource }, meta: { title } })),
  { path: '/forbidden', component: { template: '<el-result icon="warning" title="暂无页面权限" sub-title="请联系管理员分配角色和菜单权限" />' }, meta: { title: '访问权限' } },
  { path: '/:pathMatch(.*)*', redirect: '/' }, { path: '/', component: OperationsPage, props: { resource: 'dashboard' } },
] });
router.beforeEach(async to => {
  const auth = useAuth(pinia);
  if (to.meta.public) return true;
  try { await auth.load(); } catch { auth.clear(); }
  if (!auth.user) return '/login';
  if (auth.user.must_change_password && to.path !== '/password') return '/password';
  if (to.path === '/') return auth.menus[0]?.route || '/forbidden';
  if (to.path !== '/password' && to.path !== '/forbidden' && !auth.menus.some(menu => menu.route === to.path)) return '/forbidden';
  return true;
});
