export interface Menu { id: string; name: string; route: string; component: string; sort_order: number; kind?: 'directory' | 'menu' | 'button'; parent_id?: string; icon?: string; enabled?: boolean | number }
export interface User { id: string; username: string; display_name: string; must_change_password: boolean; permissions: string[]; super_admin: boolean; menus: Menu[] }
export interface Page<T = Record<string, any>> { items: T[]; total: number; page: number; size: number }
export class ApiError extends Error { constructor(public status: number, public code: string, message: string) { super(message); } }
let csrf = '';
export async function prepareCsrf() { const response = await fetch('/api/admin/v1/auth/csrf', { credentials: 'same-origin' }); if (!response.ok) throw new Error('登录服务暂时不可用'); const data = await response.json(); csrf = data.csrf_token; }
export async function api<T = any>(path: string, options: { method?: string; body?: unknown; query?: Record<string, unknown> } = {}): Promise<T> {
  const method = options.method || 'GET';
  if (method !== 'GET' && !csrf) await prepareCsrf();
  const query = new URLSearchParams(); Object.entries(options.query || {}).forEach(([key, value]) => { if (value !== '' && value !== null && value !== undefined) query.set(key, String(value)); });
  const response = await fetch(`/api/admin/v1${path}${query.size ? '?' + query : ''}`, { method, credentials: 'same-origin', headers: { 'Content-Type': 'application/json', ...(method !== 'GET' ? { 'X-CSRF-Token': csrf } : {}) }, ...(options.body === undefined ? {} : { body: JSON.stringify(options.body) }) });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) { if (data.code === 'CSRF_INVALID') csrf = ''; if (response.status === 401 && path !== '/auth/login') window.dispatchEvent(new Event('auth-expired')); throw new ApiError(response.status, data.code || 'REQUEST_FAILED', data.message || `请求失败（${response.status}）`); }
  if (data.csrf_token) csrf = data.csrf_token;
  return data as T;
}
