import { reactive } from 'vue';
export interface Account { id: string; username: string | null; display_name: string; must_change_password: boolean; providers?: string[]; token?: string; csrf_token?: string }
export class ApiError extends Error { constructor(public status: number, public code: string, message: string) { super(message); } }
export const account = reactive({ user: null as Account | null, csrf: '', wechatEnabled: false });
export function isMiniapp(): boolean {
  // #ifdef MP-WEIXIN
  return true;
  // #endif
  // #ifndef MP-WEIXIN
  return false;
  // #endif
}
export function apiBase() {
  // #ifdef H5
  // Keep browser development requests on the Vite origin, including auth cookies and SSE.
  if (import.meta.env.DEV) return '';
  // #endif
  return ((import.meta.env.VITE_API_BASE_URL as string | undefined) || (isMiniapp() ? 'http://127.0.0.1:8080' : '')).replace(/\/+$/, '');
}
export function authHeaders(): Record<string, string> { if (isMiniapp()) { const token = uni.getStorageSync('lx_user_token'); return { ...(token ? { Authorization: `Bearer ${token}` } : {}), 'X-Client-Type': 'miniapp' }; } return account.csrf ? { 'X-CSRF-Token': account.csrf } : {}; }
export function acceptAccount(user: Account) { account.user = user; if (user.csrf_token) account.csrf = user.csrf_token; if (isMiniapp() && user.token) uni.setStorageSync('lx_user_token', user.token); }
export function clearAccount() { account.user = null; if (isMiniapp()) uni.removeStorageSync('lx_user_token'); }
export async function prepareLogin() { const data = await request<{ csrf_token: string; wechat_enabled: boolean }>('/auth/csrf'); account.csrf = data.csrf_token; account.wechatEnabled = data.wechat_enabled; }
export async function request<T = any>(path: string, method = 'GET', body?: unknown, redirect = true): Promise<T> {
  if (!isMiniapp() && method !== 'GET' && !account.csrf) await prepareLogin();
  const url = apiBase() + '/api/v1' + path;
  let status: number, data: any;
  if (isMiniapp()) { const response = await new Promise<UniApp.RequestSuccessCallbackResult>((resolve, reject) => uni.request({ url, method: method as UniApp.RequestOptions['method'], data: body as any, header: { 'Content-Type': 'application/json', ...authHeaders() }, timeout: 15000, success: resolve, fail: () => reject(new Error('网络连接失败，请稍后重试。')) })); status = response.statusCode; data = response.data; }
  else { const response = await fetch(url, { method, credentials: 'include', headers: { 'Content-Type': 'application/json', ...authHeaders() }, ...(body === undefined ? {} : { body: JSON.stringify(body) }) }); status = response.status; data = await response.json().catch(() => ({})); }
  if (status < 200 || status >= 300) { if (data?.code === 'CSRF_INVALID') account.csrf = ''; if (status === 401 && path !== '/auth/login' && path !== '/auth/wechat') { clearAccount(); if (redirect) uni.reLaunch({ url: '/pages/login/index' }); } if (data?.code === 'PASSWORD_CHANGE_REQUIRED' && redirect) uni.navigateTo({ url: '/pages/account/index' }); throw new ApiError(status, data?.code || 'REQUEST_FAILED', data?.message || `请求失败（${status}）`); }
  return data as T;
}
export async function restoreAccount(redirect = true) { const user = await request<Account>('/auth/me', 'GET', undefined, redirect); acceptAccount(user); return user; }
export async function wechatLogin() { const code = await new Promise<string>((resolve, reject) => uni.login({ provider: 'weixin', success: result => resolve(result.code), fail: () => reject(new Error('无法获取微信登录凭证，请重试。')) })); const user = await request<Account>('/auth/wechat', 'POST', { code }, false); acceptAccount(user); return user; }
export function requireAccount() { if (!account.user) { uni.reLaunch({ url: '/pages/login/index' }); return false; } if (account.user.must_change_password) { uni.navigateTo({ url: '/pages/account/index' }); return false; } return true; }
