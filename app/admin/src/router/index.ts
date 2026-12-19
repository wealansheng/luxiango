import { createRouter, createWebHistory } from 'vue-router';
import { setupRouterGuards } from './guards';
import { routes } from './routes';

export const router = createRouter({
  history: createWebHistory('/admin/'),
  routes,
});

setupRouterGuards(router);
