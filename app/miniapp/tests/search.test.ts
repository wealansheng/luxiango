import assert from 'node:assert/strict';
import test from 'node:test';
import { SseParser, Utf8Decoder } from '../src/api/sse';
import { ChatSession } from '../src/api/session';
import { parseSources, safeSourceUrl } from '../src/api/sources';
import type { ChatEvent, StreamCallbacks } from '../src/types/chat';

const source = { id: '1', title: '上海地铁公告', url: 'https://www.shmetro.com/notice', site_name: 'www.shmetro.com', retrieved_at: '2026-12-15T10:00:00+08:00' };

test('search metadata streams byte by byte without leaking into the answer or completing the turn', () => {
  const events: ChatEvent[] = [];
  const decoder = new Utf8Decoder();
  const parser = new SseParser(event => events.push(event));
  const input = 'event: status\ndata: {"stage":"web_search","message":"正在联网查询"}\n\n'
    + `event: sources\ndata: ${JSON.stringify({ sources: [{ ...source, internal: 'private summary' }] })}\n\n`
    + 'event: answer_delta\ndata: {"content":"联网检索参考 [1]"}\n\nevent: done\ndata: {}\n\n';
  for (const byte of new TextEncoder().encode(input)) parser.push(decoder.push(new Uint8Array([byte])));
  decoder.finish(); parser.finish();
  assert.deepEqual(events.map(event => event.type), ['status', 'sources', 'answer_delta', 'done']);
  assert.deepEqual(events[1], { type: 'sources', sources: [source] });
});

test('sources reject executable links, credentials, local targets, duplicates and invalid dates', () => {
  for (const url of ['javascript:alert(1)', 'file:///x', 'https://user:pass@example.com', 'http://localhost/x', 'http://127.0.0.1/x', 'https://x.local/a']) {
    assert.equal(safeSourceUrl(url), false);
    assert.throws(() => parseSources([{ ...source, url }]));
  }
  assert.throws(() => parseSources([source, source]));
  assert.throws(() => parseSources([{ ...source, published_at: 'unknown' }]));
  assert.throws(() => parseSources([{ ...source, id: '6' }]));
  assert.equal(parseSources([source])[0].published_at, undefined);
});

test('status and sources stay out of chat history, survive partial errors and reset on retry', () => {
  const calls: StreamCallbacks[] = [];
  const session = new ChatSession((_request, callbacks) => { calls.push(callbacks); return { abort() {} }; });
  session.send('上海攻略');
  calls[0].onEvent({ type: 'status', stage: 'web_search', message: '正在联网查询' });
  calls[0].onEvent({ type: 'sources', sources: [source] });
  assert.equal(session.busy, true);
  assert.equal(session.turns[0].assistant, '');
  assert.equal(session.turns[0].stage, '正在联网查询');
  calls[0].onEvent({ type: 'answer_delta', content: '部分回复 [1]' });
  calls[0].onError(new Error('中断'));
  assert.equal(session.turns[0].sources.length, 1);
  assert.equal(session.turns[0].stage, '');
  session.retry(session.turns[0].id);
  assert.deepEqual(session.turns[0].sources, []);
  calls[1].onEvent({ type: 'answer_delta', content: '联网检索参考 [1]' });
  calls[1].onEvent({ type: 'sources', sources: [source] });
  calls[1].onEvent({ type: 'done' });
  session.send('继续');
  assert.deepEqual(session.turns[1].history, [{ role: 'user', content: '上海攻略' }, { role: 'assistant', content: '联网检索参考 [1]' }]);
  assert.deepEqual(session.turns[1].sources, []);
});

test('travel date is a supported HITL field and status cannot masquerade as a valid final answer', () => {
  const events: ChatEvent[] = [];
  const parser = new SseParser(event => events.push(event));
  parser.push(`event: input_required\ndata: ${JSON.stringify({ question: '请补充日期', fields: ['travel_date'], resume_token: 'a'.repeat(43) })}\n\n`);
  assert.equal(events[0].type, 'input_required');
  const session = new ChatSession((_request, callbacks) => {
    callbacks.onEvent({ type: 'status', stage: 'web_search', message: '正在联网查询' });
    callbacks.onEvent({ type: 'done' });
    return { abort() {} };
  });
  session.send('查询');
  assert.equal(session.turns[0].status, 'failed');
});

test('input_required accepts arbitrary safe field keys and rejects duplicates or reserved names', () => {
  const events: ChatEvent[] = [];
  const frame = (fields: string[]) => `event: input_required\ndata: ${JSON.stringify({ question: '确认游玩安排', fields, resume_token: 'a'.repeat(43) })}\n\n`;
  new SseParser(event => events.push(event)).push(frame(['budget_1', 'pace', 'interests', 'trip_days', 'meeting_place']));
  assert.equal(events[0].type, 'input_required');
  for (const fields of [['budget', 'budget'], ['constructor'], ['__proto__']]) {
    assert.throws(() => new SseParser(() => {}).push(frame(fields)));
  }
});
