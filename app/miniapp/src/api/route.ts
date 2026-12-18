import type { RouteData, RoutePoint } from '../types/chat';

const fail = (): never => { throw new Error('路线数据格式异常。'); };
function numeric(value: unknown, min: number, max: number): value is number {
  return typeof value === 'number' && Number.isFinite(value) && value >= min && value <= max;
}
function point(value: unknown): RoutePoint {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return fail();
  const p = value as Record<string, unknown>;
  if (typeof p.name !== 'string' || !p.name.trim() || p.name.length > 160
    || typeof p.address !== 'string' || p.address.length > 160 || !numeric(p.latitude, -90, 90) || !numeric(p.longitude, -180, 180)) return fail();
  return { name: p.name, address: p.address, latitude: p.latitude, longitude: p.longitude };
}

export function parseRoute(value: unknown): RouteData {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return fail();
  const r = value as Record<string, unknown>;
  if (!['recommended', 'fewer_transfers', 'less_walking', 'fastest'].includes(String(r.preference))
    || !numeric(r.duration_seconds, 0.001, 604800)
    || r.walking_distance_meters !== null && !numeric(r.walking_distance_meters, 0, 1000000)
    || !numeric(r.transfers, 0, 40) || !Number.isInteger(r.transfers)
    || !Array.isArray(r.lines) || r.lines.length > 40
    || !r.lines.every((line): line is string => typeof line === 'string' && !!line.trim() && line.length <= 160)) return fail();
  return { origin: point(r.origin), destination: point(r.destination), preference: r.preference as RouteData['preference'],
    duration_seconds: r.duration_seconds, walking_distance_meters: r.walking_distance_meters as number | null,
    transfers: r.transfers, lines: [...r.lines] };
}

export function rememberRoute(routes: RouteData[], route: RouteData): RouteData[] {
  const identity = (value: RouteData) => JSON.stringify([value.origin, value.destination]);
  const index = routes.findIndex(item => identity(item) === identity(route));
  if (index < 0) return [...routes, route];
  return routes.map((item, position) => position === index ? route : item);
}

/** 固定腾讯地图 HTTPS URI，不接受服务端或模型提供任意外链，也不依赖小程序 URL/URLSearchParams。 */
export function routeUrl(route: RouteData): string {
  const data = parseRoute(route);
  const params = { type: 'bus', from: data.origin.name, fromcoord: `${data.origin.latitude},${data.origin.longitude}`,
    to: data.destination.name, tocoord: `${data.destination.latitude},${data.destination.longitude}`, coord_type: '2',
    policy: data.preference === 'fewer_transfers' ? '1' : data.preference === 'less_walking' ? '2' : '0', referer: 'luxiango' };
  return 'https://apis.map.qq.com/uri/v1/routeplan?' + Object.entries(params)
    .map(([key, value]) => `${key}=${encodeURIComponent(value)}`).join('&');
}
