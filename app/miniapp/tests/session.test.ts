import assert from 'node:assert/strict';
import test from 'node:test';
import { ChatSession } from '../src/api/session';
import type { ChatRequest, StreamCallbacks } from '../src/types/chat';

function setup() {
  const calls: { request: ChatRequest; callbacks: StreamCallbacks; aborted: boolean }[] = [];
  const session = new ChatSession((request, callbacks) => {
    const call = { request, callbacks, aborted: false }; calls.push(call);
    return { abort: () => { call.aborted = true; } };
  });
  return { session, calls };
}

test('blocks repeated sends and submits completed history once', () => {
  const { session, calls } = setup();
  assert.equal(session.send(' 上海 '), true);
  assert.equal(session.send('duplicate'), false);
  calls[0].callbacks.onEvent({ type: 'answer_delta', content: '查什么？' });
  calls[0].callbacks.onEvent({ type: 'done' });
  session.send('71路');
  assert.deepEqual(calls[1].request, { messages: [{ role: 'user', content: '上海' },
    { role: 'assistant', content: '查什么？' }], message: '71路' });
});

test('keeps partial failed text and retry replaces it without duplicating history', () => {
  const { session, calls } = setup();
  session.send('公交');
  calls[0].callbacks.onEvent({ type: 'answer_delta', content: '部分回复' });
  calls[0].callbacks.onError(new Error('网络中断'));
  assert.equal(session.turns[0].assistant, '部分回复');
  assert.equal(session.busy, false);
  session.retry(session.turns[0].id);
  assert.equal(session.turns.length, 1);
  assert.equal(session.turns[0].assistant, '');
  assert.deepEqual(calls[1].request, { messages: [], message: '公交' });
  calls[1].callbacks.onError(new Error('fail'));
  session.send('新的问题');
  assert.deepEqual(calls[2].request.messages, []);
});

test('late callbacks after disposal cannot update a new conversation', () => {
  const { session, calls } = setup();
  session.send('old'); session.reset(); session.send('new');
  assert.equal(calls[0].aborted, true);
  calls[0].callbacks.onEvent({ type: 'answer_delta', content: 'old answer' });
  calls[0].callbacks.onEvent({ type: 'done' });
  assert.equal(session.turns.length, 1);
  assert.equal(session.turns[0].assistant, '');
  assert.equal(session.busy, true);
});

test('retry ignores late callbacks from the previous attempt of the same turn', () => {
  const { session, calls } = setup();
  session.send('上海');
  calls[0].callbacks.onError(new Error('disconnected'));
  session.retry(session.turns[0].id);
  calls[0].callbacks.onEvent({ type: 'answer_delta', content: 'stale' });
  calls[0].callbacks.onEvent({ type: 'done' });
  assert.equal(session.turns[0].assistant, '');
  assert.equal(session.busy, true);
  calls[1].callbacks.onEvent({ type: 'answer_delta', content: 'new reply' });
  calls[1].callbacks.onEvent({ type: 'done' });
  assert.equal(session.turns[0].assistant, 'new reply');
});

test('human input sends a resume capability once and clears it after completion', () => {
  const { session, calls } = setup();
  session.send('上海去虹桥火车站');
  calls[0].callbacks.onEvent({ type: 'answer_delta', content: '请补充起点' });
  calls[0].callbacks.onEvent({ type: 'input_required', question: '请补充起点', fields: ['origin'], resume_token: 'a'.repeat(43) });
  calls[0].callbacks.onEvent({ type: 'done' });
  assert.deepEqual(session.waitingFields, ['origin']);
  assert.equal(session.busy, false);
  session.send('人民广场');
  assert.equal(calls[1].request.resume_token, 'a'.repeat(43));
  calls[1].callbacks.onEvent({ type: 'answer_delta', content: '地铁2号线' });
  calls[1].callbacks.onEvent({ type: 'done' });
  session.send('谢谢');
  assert.equal(calls[2].request.resume_token, undefined);
  assert.deepEqual(session.waitingFields, []);
});

test('expired human input and a new chat cannot reuse old capabilities', () => {
  const { session, calls } = setup();
  session.send('路线');
  calls[0].callbacks.onEvent({ type: 'answer_delta', content: '起点？' });
  calls[0].callbacks.onEvent({ type: 'input_required', question: '起点？', fields: ['origin'], resume_token: 'a'.repeat(43) });
  calls[0].callbacks.onEvent({ type: 'done' });
  session.send('人民广场');
  calls[1].callbacks.onEvent({ type: 'error', code: 'HITL_EXPIRED', message: '已过期' });
  session.retry(session.turns[1].id);
  assert.equal(calls[2].request.resume_token, undefined);
  session.reset();
  session.send('新的路线');
  assert.equal(calls[3].request.resume_token, undefined);
});
