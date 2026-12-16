import assert from 'node:assert/strict';
import test from 'node:test';
import { ChatSession } from '../src/api/session';
import type { ChatRequest, StreamCallbacks } from '../src/types/chat';
import type { ConversationDetail } from '../src/api/conversations';

function setup() { const calls: { request: ChatRequest; callbacks: StreamCallbacks }[] = []; const session = new ChatSession((request, callbacks) => { calls.push({ request, callbacks }); return { abort() {} }; }); return { session, calls }; }
const id = 'a1a1a1a1-0000-4000-8000-000000000001';
test('persisted requests send identifiers and let the server assemble history', () => {
  const { session, calls } = setup(); session.conversationId = id;
  session.send('第一轮'); calls[0]!.callbacks.onEvent({ type: 'answer_delta', content: '回答' }); calls[0]!.callbacks.onEvent({ type: 'done' }); session.send('下一轮');
  assert.equal(calls[1]!.request.conversation_id, id); assert.deepEqual(calls[1]!.request.messages, []);
  assert.match(calls[1]!.request.client_message_id!, /^[a-f0-9-]{36}$/); assert.notEqual(calls[0]!.request.client_request_id, calls[1]!.request.client_request_id);
});
test('retry retains the logical message ID and creates a new execution ID', () => {
  const { session, calls } = setup(); session.conversationId = id; session.send('请求'); calls[0]!.callbacks.onError(new Error('断线')); session.retry(session.turns[0]!.id);
  assert.equal(calls[0]!.request.client_message_id, calls[1]!.request.client_message_id); assert.notEqual(calls[0]!.request.client_request_id, calls[1]!.request.client_request_id);
  session.reset(); assert.equal(session.conversationId, ''); assert.equal(session.turns.length, 0);
});
test('history restores a failed confirmation submission with its still-valid capability', () => {
  const { session, calls } = setup(), token = 'r'.repeat(43);
  const detail: ConversationDetail = { conversation: { id, title: '历史', updated_at: '2026-12-16T03:00:00Z' }, turns: [{ id: 'turn', client_message_id: id, user_text: '确认', assistant_text: '', status: 'failed', error_message: '表单错误', human_submission: { action: 'submit', values: { origin: '起点' } }, artifacts: {} }], pending_input: { question: '请选择起点', fields: ['origin'], resume_token: token } };
  session.restore(detail); assert.equal(session.showHumanInput, true); assert.equal(session.turns[0]!.error, '表单错误'); session.retry(1);
  assert.equal(calls[0]!.request.resume_token, token); assert.deepEqual(calls[0]!.request.human_input, detail.turns[0]!.human_submission); assert.equal(calls[0]!.request.client_message_id, id);
});
