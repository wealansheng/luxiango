import assert from 'node:assert/strict';
import test from 'node:test';
import { parseRoute, routeUrl } from '../src/api/route';
import { SseParser, Utf8Decoder } from '../src/api/sse';
import { ChatSession } from '../src/api/session';
import type { ChatEvent, ChatRequest, RouteData, StreamCallbacks } from '../src/types/chat';
import type { ConversationDetail } from '../src/api/conversations';

const route: RouteData = { origin: { name: '人民广场 & 北门', address: '上海', latitude: 31.228825, longitude: 121.474948 },
  destination: { name: '虹桥火车站', address: '', latitude: 31.193918, longitude: 121.320123 },
  preference: 'less_walking', duration_seconds: 1800, walking_distance_meters: 120, transfers: 0, lines: ['地铁2号线'] };

test('route SSE parses Chinese byte splits and only retains public fields without finishing a turn', () => {
  const events: ChatEvent[] = [];
  const decoder = new Utf8Decoder();
  const parser = new SseParser(event => events.push(event));
  const raw = `event: route\ndata: ${JSON.stringify({ ...route, key: 'private', provider: 'private' })}\n\n`;
  for (const byte of new TextEncoder().encode(raw)) parser.push(decoder.push(new Uint8Array([byte])));
  decoder.finish(); parser.finish();
  assert.deepEqual(events, [{ type: 'route', route }]);
});

test('invalid coordinates, units, transfer count and oversized lines cannot become clickable map data', () => {
  for (const bad of [{ origin: { ...route.origin, latitude: NaN } }, { destination: { ...route.destination, longitude: 200 } },
    { preference: 'evil' }, { duration_seconds: 0 }, { duration_seconds: '1800' }, { walking_distance_meters: -1 },
    { transfers: 1.5 }, { lines: ['x'.repeat(161)] }, { lines: new Array(41).fill('line') }]) {
    assert.throws(() => parseRoute({ ...route, ...bad }));
  }
  assert.equal(parseRoute({ ...route, walking_distance_meters: null }).walking_distance_meters, null);
});

test('H5 and copied WeChat route URLs use fixed HTTPS host, actual GCJ02 points and escaped Chinese names without secrets', () => {
  const url = new URL(routeUrl(route));
  assert.equal(url.origin, 'https://apis.map.qq.com');
  assert.equal(url.pathname, '/uri/v1/routeplan');
  assert.equal(url.searchParams.get('from'), route.origin.name);
  assert.equal(url.searchParams.get('fromcoord'), '31.228825,121.474948');
  assert.equal(url.searchParams.get('tocoord'), '31.193918,121.320123');
  assert.equal(url.searchParams.get('policy'), '2');
  assert.equal(url.searchParams.get('coord_type'), '2');
  assert.equal(url.searchParams.has('key'), false);
  assert.equal(new URL(routeUrl({ ...route, preference: 'fewer_transfers' })).searchParams.get('policy'), '1');
});

test('route cards survive interruptions, reset on retry and stay out of subsequent model history', () => {
  const callbacks: StreamCallbacks[] = [], requests: ChatRequest[] = [];
  const session = new ChatSession((request, handlers) => { requests.push(request); callbacks.push(handlers); return { abort() {} }; });
  session.send('规划路线');
  callbacks[0].onEvent({ type: 'route', route });
  assert.equal(session.busy, true);
  assert.equal(session.turns[0].assistant, '');
  callbacks[0].onError(new Error('中断'));
  assert.deepEqual(session.turns[0].route, route);
  assert.deepEqual(session.turns[0].routes, [route]);
  session.retry(1);
  assert.equal(session.turns[0].route, undefined);
  assert.deepEqual(session.turns[0].routes, []);
  callbacks[1].onEvent({ type: 'route', route });
  callbacks[1].onEvent({ type: 'answer_delta', content: '乘坐地铁2号线' });
  callbacks[1].onEvent({ type: 'done' });
  session.send('继续');
  assert.deepEqual(requests[2].messages, [{ role: 'user', content: '规划路线' }, { role: 'assistant', content: '乘坐地铁2号线' }]);
  assert.equal(session.turns[1].route, undefined);
  session.reset();
  assert.deepEqual(session.turns, []);
});

test('multiple route events retain every leg with independent map links, and replace updated legs in place', () => {
  const callbacks: StreamCallbacks[] = [];
  const session = new ChatSession((_request, handlers) => { callbacks.push(handlers); return { abort() {} }; });
  const second = { ...route, origin: route.destination, destination: { ...route.origin, name: '第三站', latitude: 31.3 } };
  session.send('从人民广场到虹桥再到第三站');
  callbacks[0].onEvent({ type: 'route', route });
  callbacks[0].onEvent({ type: 'route', route: second });
  callbacks[0].onEvent({ type: 'route', route: { ...route, duration_seconds: 2400 } });
  assert.equal(session.turns[0].routes.length, 2);
  assert.equal(session.turns[0].routes[0].duration_seconds, 2400);
  assert.deepEqual(session.turns[0].routes[1], second);
  const urls = session.turns[0].routes.map(leg => new URL(routeUrl(leg)));
  assert.equal(urls[0].searchParams.get('to'), route.destination.name);
  assert.equal(urls[1].searchParams.get('from'), route.destination.name);
  assert.equal(urls[1].searchParams.get('to'), '第三站');
  callbacks[0].onError(new Error('中断'));
  assert.equal(session.turns[0].routes.length, 2);
  session.retry(1);
  assert.deepEqual(session.turns[0].routes, []);
});

test('history restores all legs and remains compatible with the legacy single route', () => {
  const second = { ...route, origin: route.destination, destination: { ...route.origin, name: '第三站' } };
  const detail: ConversationDetail = {
    conversation: { id: 'history', title: '路线', updated_at: '2026-12-18T00:00:00Z' }, pending_input: {},
    turns: [{ id: 'turn', client_message_id: 'client', user_text: '路线', assistant_text: '已查询', status: 'complete',
      error_message: '', artifacts: { routes: [route, second], route: second } }],
  };
  const session = new ChatSession(() => ({ abort() {} }));
  session.restore(detail);
  assert.deepEqual(session.turns[0].routes, [route, second]);
  detail.turns[0].artifacts = { route };
  session.restore(detail);
  assert.deepEqual(session.turns[0].routes, [route]);
});
