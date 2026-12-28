import { createRouter, createWebHistory } from 'vue-router';
import { setupRouterGuards } from './guards';
import { routes } from './routes';

export const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes,
});

setupRouterGuards(router);
