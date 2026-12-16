export function safePublicUrl(value: unknown): value is string {
  if (typeof value !== 'string' || value.length > 2048 || /[\s\u0000-\u001f]/.test(value)) return false;
  // URL is not available on every WeChat runtime; validate the absolute authority directly.
  const match = /^https?:\/\/([^/?#]+)(?:[/?#]|$)/i.exec(value);
  if (!match || match[1].includes('@')) return false;
  const host = match[1].replace(/:\d+$/, '').toLowerCase();
  return /^[a-z0-9.-]+$/.test(host) && host.includes('.') && !host.endsWith('.local')
    && !host.endsWith('.localhost') && !/^\d+(\.\d+){3}$/.test(host);
}

