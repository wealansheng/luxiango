import assert from 'node:assert/strict';
import test from 'node:test';
import { SseParser, Utf8Decoder } from '../src/api/sse';
import type { ChatEvent } from '../src/types/chat';

test('UTF-8 Chinese and emoji survive every possible byte boundary', () => {
  const text = '上海公交，下一站🚍';
  const bytes = new TextEncoder().encode(text);
  for (let split = 0; split <= bytes.length; split++) {
    const decoder = new Utf8Decoder();
    const result = decoder.push(bytes.slice(0, split)) + decoder.push(bytes.slice(split));
    decoder.finish();
    assert.equal(result, text);
  }
  const decoder = new Utf8Decoder();
  assert.equal([...bytes].map(byte => decoder.push(new Uint8Array([byte]))).join(''), text);
  decoder.finish();
});

test('UTF-8 rejects overlong, surrogate and truncated characters', () => {
  for (const bytes of [[0xc0, 0x80], [0xed, 0xa0, 0x80], [0xf4, 0x90, 0x80, 0x80]]) {
    assert.throws(() => new Utf8Decoder().push(new Uint8Array(bytes)));
  }
  const decoder = new Utf8Decoder();
  decoder.push(new Uint8Array([0xe4]));
  assert.throws(() => decoder.finish());
});

test('SSE handles byte-at-a-time input, CRLF, comments and merged events', () => {
  const events: ChatEvent[] = [];
  const parser = new SseParser(event => events.push(event));
  const decoder = new Utf8Decoder();
  const input = ': ping\r\n\r\nevent: answer_delta\r\ndata: {"content":"上海"}\r\n\r\n'
    + 'event: answer_delta\ndata: {"content":"🚍"}\n\nevent: done\ndata: {}\n\n';
  for (const byte of new TextEncoder().encode(input)) parser.push(decoder.push(new Uint8Array([byte])));
  decoder.finish(); parser.finish();
  assert.deepEqual(events, [{ type: 'answer_delta', content: '上海' }, { type: 'answer_delta', content: '🚍' }, { type: 'done' }]);
});

test('SSE rejects partial and malformed events without rendering them', () => {
  const events: ChatEvent[] = [];
  const parser = new SseParser(event => events.push(event));
  parser.push('event: answer_delta\ndata: {"content":"unfinished"}\n');
  assert.throws(() => parser.finish());
  assert.deepEqual(events, []);
  assert.throws(() => new SseParser(() => undefined).push('event: done\ndata: []\n\n'));
  assert.throws(() => new SseParser(() => undefined).push('event: internal\ndata: {}\n\n'));
});

test('SSE supports multiple data lines and bounded frames', () => {
  const events: ChatEvent[] = [];
  const parser = new SseParser(event => events.push(event));
  parser.push('event: answer_delta\ndata: {\ndata: "content": "hi"}\n\n');
  assert.deepEqual(events, [{ type: 'answer_delta', content: 'hi' }]);
  assert.throws(() => new SseParser(() => undefined).push('x'.repeat(131073)));
});

test('input_required is parsed with its resume capability before done', () => {
  const events: ChatEvent[] = [];
  const parser = new SseParser(event => events.push(event));
  const token = 'a'.repeat(43);
  parser.push(`event: input_required\ndata: ${JSON.stringify({ question: '请补充起点', fields: ['origin'], resume_token: token })}\n\nevent: done\ndata: {}\n\n`);
  parser.finish();
  assert.deepEqual(events, [{ type: 'input_required', question: '请补充起点', fields: ['origin'], resume_token: token }, { type: 'done' }]);
  assert.throws(() => new SseParser(() => undefined).push('event: input_required\ndata: {"question":"?","fields":["secret"],"resume_token":"bad"}\n\n'));
});
