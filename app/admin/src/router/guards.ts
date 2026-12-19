import type { Router } from 'vue-router';
import { pinia, useAuth } from '../store';

export function setupRouterGuards(router: Router) {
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
}
