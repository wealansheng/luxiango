import assert from 'node:assert/strict';
import test from 'node:test';
import { SseParser, Utf8Decoder } from '../src/api/sse';
import { ChatSession } from '../src/api/session';
import { safePublicUrl } from '../src/api/safe-url';
import type { ChatEvent } from '../src/types/chat';

test('route preparation status streams without masquerading as an answer', () => {
  const events: ChatEvent[] = [], decoder = new Utf8Decoder();
  const parser = new SseParser(event => events.push(event));
  const input = 'event: status\ndata: {"stage":"answer","message":"正在核验路线"}\n\nevent: answer_delta\ndata: {"content":"已核验路线"}\n\nevent: done\ndata: {}\n\n';
  for (const byte of new TextEncoder().encode(input)) parser.push(decoder.push(new Uint8Array([byte])));
  decoder.finish(); parser.finish();
  assert.deepEqual(events.map(event => event.type), ['status', 'answer_delta', 'done']);
});

test('markdown links reject unsafe external targets', () => {
  for (const url of ['javascript:alert(1)', 'file:///x', 'https://user:pass@example.com', 'http://localhost/x', 'http://127.0.0.1/x', 'https://x.local/a']) assert.equal(safePublicUrl(url), false);
  assert.equal(safePublicUrl('https://example.com/article'), true);
});

test('travel date is a supported HITL field and status cannot masquerade as a valid final answer', () => {
  const events: ChatEvent[] = [];
  const parser = new SseParser(event => events.push(event));
  parser.push(`event: input_required\ndata: ${JSON.stringify({ question: '请补充日期', fields: ['travel_date'], resume_token: 'a'.repeat(43) })}\n\n`);
  assert.equal(events[0].type, 'input_required');
  const session = new ChatSession((_request, callbacks) => {
    callbacks.onEvent({ type: 'status', stage: 'answer', message: '正在整理回复' });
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
