import type { Source } from '../types/chat';

export function safeSourceUrl(value: unknown): value is string {
  if (typeof value !== 'string' || value.length > 2048 || /[\s\u0000-\u001f]/.test(value)) return false;
  // URL is not available on every WeChat runtime; validate the absolute authority directly.
  const match = /^https?:\/\/([^/?#]+)(?:[/?#]|$)/i.exec(value);
  if (!match || match[1].includes('@')) return false;
  const host = match[1].replace(/:\d+$/, '').toLowerCase();
  return /^[a-z0-9.-]+$/.test(host) && host.includes('.') && !host.endsWith('.local')
    && !host.endsWith('.localhost') && !/^\d+(\.\d+){3}$/.test(host);
}

export function parseSources(value: unknown): Source[] {
  const fail = () => { throw new Error('回复来源格式异常。'); };
  if (!Array.isArray(value) || value.length > 5) return fail();
  const ids = new Set<string>();
  return value.map(item => {
    if (!item || typeof item !== 'object' || !/^[1-5]$/.test(item.id) || ids.has(item.id)
      || typeof item.title !== 'string' || !item.title.trim() || item.title.length > 160
      || !safeSourceUrl(item.url) || typeof item.site_name !== 'string' || item.site_name.length > 160
      || typeof item.retrieved_at !== 'string' || item.retrieved_at.length > 40 || !Number.isFinite(Date.parse(item.retrieved_at))
      || item.published_at !== undefined && (typeof item.published_at !== 'string' || item.published_at.length > 40 || !Number.isFinite(Date.parse(item.published_at)))) return fail();
    ids.add(item.id);
    return { id: item.id, title: item.title, url: item.url, site_name: item.site_name, retrieved_at: item.retrieved_at,
      ...(item.published_at === undefined ? {} : { published_at: item.published_at }) };
  });
}
