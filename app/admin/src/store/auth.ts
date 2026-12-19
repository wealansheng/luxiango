import { defineStore } from 'pinia';
import { api } from '../api';
import type { User } from '../types/auth';
import { menusFor, menuTreeFor, can } from '../utils/access';
export const useAuth = defineStore('auth', { state: () => ({ user: null as User | null, checked: false }), getters: { menus: state => state.user ? menusFor(state.user) : [], menuTree: state => state.user ? menuTreeFor(state.user) : [] }, actions: {
  async load() { this.user = await api<User>('/auth/me'); this.checked = true; },
  allowed(permission: string) { return can(this.user, permission); },
  async logout() { await api('/auth/logout', { method: 'POST' }); this.user = null; this.checked = true; },
  clear() { this.user = null; this.checked = true; },
} });
