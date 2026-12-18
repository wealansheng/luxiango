import assert from 'node:assert/strict';
import test from 'node:test';
import { humanSummary, initialValues, parseHumanCard, submittedValues, submittedCustomValues, validateValues } from '../src/api/human';
import { ChatSession } from '../src/api/session';
import type { ChatRequest, HumanCard, StreamCallbacks } from '../src/types/chat';

const card: HumanCard = { title: '出行信息', submit_label: '提交', cancel_label: '取消', fields: [
  { key: 'origin', label: '起点', type: 'text', required: true, max_length: 100, default: '' },
  { key: 'preference', label: '路线偏好', type: 'single_select', required: true, default: 'recommended',
    options: [{ value: 'recommended', label: '综合推荐' }, { value: 'less_walking', label: '少步行' }] },
  { key: 'display_options', label: '展示信息', type: 'multi_select', required: false, default: ['walking'],
    options: [{ value: 'walking', label: '步行距离' }, { value: 'alternatives', label: '其他方案' }] },
] };

test('agent-defined fields render and retain arbitrary typed values without a business whitelist', () => {
  const custom = parseHumanCard({ title: '安排游玩', submit_label: '确认', cancel_label: '取消', fields: [
    { key: 'budget_1', type: 'text', label: '预算', required: true, default: '', max_length: 100 },
    { key: 'pace', type: 'single_select', label: '节奏', required: true, default: 'relaxed', options: [{ value: 'relaxed', label: '轻松' }] },
    { key: 'interests', type: 'multi_select', label: '兴趣', required: false, default: [], options: [{ value: 'food', label: '美食' }] },
  ] });
  const values = { ...initialValues(custom), budget_1: ' 200 ', interests: ['food'] };
  assert.deepEqual(validateValues(custom, values), {});
  assert.deepEqual(submittedValues(custom, values), { budget_1: '200', pace: 'relaxed', interests: ['food'] });
  assert.match(humanSummary(custom, values), /轻松/);
  const multiple = parseHumanCard({ title: '选择兴趣', submit_label: '提交', cancel_label: '取消', fields: [
    { key: 'interests', type: 'multi_select', label: '兴趣', required: false, default: [],
      options: ['a', 'b', 'c', 'd', 'e'].map(value => ({ value, label: value })) },
  ] });
  assert.match(validateValues(multiple, { interests: ['a', 'b', 'c', 'd', 'e'] }).interests, /最多选择4项/);
});

test('card schema supports text, radio and multi select and rejects executable or unknown shapes', () => {
  assert.equal(parseHumanCard(card).fields.length, 3);
  for (const field of [{ key: '__proto__', type: 'text', label: 'bad', required: true, max_length: 10, default: '' },
    { key: 'bad', type: 'iframe', label: 'bad', required: false },
    { ...card.fields[1], default: 'not-an-option' }]) {
    assert.throws(() => parseHumanCard({ ...card, fields: [field] }));
  }
});

test('validation and submission trim text and preserve multi selection without mutable references', () => {
  const values = initialValues(card);
  assert.equal(validateValues(card, values).origin, '请填写或选择起点');
  values.origin = ' 人民广场 ';
  values.preference = 'less_walking';
  values.display_options = ['walking', 'alternatives'];
  assert.deepEqual(validateValues(card, values), {});
  const submitted = submittedValues(card, values);
  assert.equal(submitted.origin, '人民广场');
  (values.display_options as string[]).pop();
  assert.deepEqual(submitted.display_options, ['walking', 'alternatives']);
  assert.match(humanSummary(card, submitted), /少步行/);
  assert.match(humanSummary(card, submitted), /其他方案/);
  assert.ok(validateValues(card, { ...submitted, display_options: ['invented'] }).display_options);
});

test('conditional text fields are required only when custom choice is selected', () => {
  const choices = parseHumanCard({ ...card, fields: [
    { key: 'origin_choice', type: 'single_select', label: '起点', required: true, default: '', options: [
      { value: 'choice_0', label: '人民广场', description: '黄浦区' }, { value: 'custom', label: '其他' }] },
    { key: 'origin', type: 'text', label: '其他起点', required: true, max_length: 100, default: '',
      visible_when: { field: 'origin_choice', value: 'custom' } },
  ] });
  assert.deepEqual(validateValues(choices, { origin_choice: 'choice_0' }), {});
  assert.deepEqual(submittedValues(choices, { origin_choice: 'choice_0', origin: 'hidden' }), { origin_choice: 'choice_0' });
  assert.ok(validateValues(choices, { origin_choice: 'custom', origin: '' }).origin);
  assert.match(humanSummary(choices, { origin_choice: 'choice_0' }), /黄浦区/);
});

test('single-choice other text satisfies required input and cannot impersonate a declared option', () => {
  const single: HumanCard = {...card,fields:[{...card.fields[1],default:''}]};
  assert.deepEqual(validateValues(single,{preference:''},{preference:'  少走楼梯  '}),{});
  assert.deepEqual(submittedCustomValues(single,{preference:''},{preference:'  少走楼梯  '}),{preference:'少走楼梯'});
  assert.match(humanSummary(single,{preference:''},{preference:'少走楼梯'}),/其他：少走楼梯/);
  assert.ok(validateValues(single,{preference:'recommended'},{preference:'步行'}).preference);
  assert.ok(validateValues(single,{preference:''},{preference:'   '}).preference);
  assert.ok(validateValues(single,{preference:''},{preference:'x'.repeat(161)}).preference);
  assert.ok(validateValues(single,{preference:''},{unknown:'注入'}).unknown);
});

test('multi-choice other text coexists with declared options and counts toward the four-item limit', () => {
  const multi: HumanCard = {...card,fields:[{key:'interests',label:'兴趣',type:'multi_select',required:true,default:[],
    options:['a','b','c','d'].map(value=>({value,label:value}))}]};
  assert.deepEqual(validateValues(multi,{interests:[]},{interests:'骑行'}),{});
  assert.deepEqual(validateValues(multi,{interests:['a','b','c']},{interests:'骑行'}),{});
  assert.ok(validateValues(multi,{interests:['a','b','c','d']},{interests:'骑行'}).interests);
  assert.match(humanSummary(multi,{interests:['a']},{interests:'骑行'}),/a、其他：骑行/);
});

test('other input is submitted as user text separately from verified option values', () => {
  const {session,calls}=setup();
  assert.equal(session.submitHuman({origin:'人民广场',preference:'',display_options:['walking']},{preference:'少走楼梯'}),true);
  assert.deepEqual(calls[1].request.human_input?.custom_values,{preference:'少走楼梯'});
  assert.equal(calls[1].request.human_input?.values.preference,'');
  assert.match(calls[1].request.message,/其他：少走楼梯/);
});

function setup() {
  const calls: { request: ChatRequest; callbacks: StreamCallbacks }[] = [];
  const session = new ChatSession((request, callbacks) => { calls.push({ request, callbacks }); return { abort() {} }; });
  session.send('上海到虹桥火车站');
  calls[0].callbacks.onEvent({ type: 'answer_delta', content: '请补充起点' });
  calls[0].callbacks.onEvent({ type: 'input_required', question: '请补充起点', fields: ['origin'], resume_token: 'a'.repeat(43), card });
  calls[0].callbacks.onEvent({ type: 'done' });
  return { session, calls };
}

test('form submit immediately hides the card, blocks duplicate clicks and removes it on completion', () => {
  const { session, calls } = setup();
  assert.equal(session.showHumanInput, true);
  assert.equal(session.submitHuman({ origin: '' }), false);
  assert.equal(session.showHumanInput, true);
  assert.equal(calls.length, 1);
  assert.equal(session.submitHuman({ origin: '人民广场', preference: 'less_walking', display_options: ['walking'] }), true);
  assert.equal(session.showHumanInput, false);
  assert.ok(session.humanInput); // Hidden instead of discarded, so validation errors can restore the same form.
  assert.equal(session.submitHuman({ origin: 'duplicate' }), false);
  assert.equal(calls[1].request.resume_token, 'a'.repeat(43));
  assert.deepEqual(calls[1].request.human_input, { action: 'submit', values: { origin: '人民广场', preference: 'less_walking', display_options: ['walking'] } });
  calls[1].callbacks.onEvent({ type: 'answer_delta', content: '路线结果' });
  assert.equal(session.showHumanInput, false);
  calls[1].callbacks.onEvent({ type: 'done' });
  assert.equal(session.humanInput, null);
  assert.equal(session.showHumanInput, false);
});

test('server form validation preserves card and capability so corrected values can be resubmitted', () => {
  const { session, calls } = setup();
  session.submitHuman({ origin: '人民广场' });
  assert.equal(session.showHumanInput, false);
  calls[1].callbacks.onEvent({ type: 'error', code: 'HITL_VALIDATION', message: '请确认地点' });
  assert.equal(session.humanInput?.resume_token, 'a'.repeat(43));
  assert.equal(session.humanError, '请确认地点');
  assert.equal(session.showHumanInput, true);
  assert.equal(session.submitHuman({ origin: '人民广场地铁站' }), true);
  assert.equal(calls[2].request.resume_token, 'a'.repeat(43));
});

test('cancel button resumes cancellation and expired structured submits can retry without stale payload', () => {
  const { session, calls } = setup();
  assert.equal(session.cancelHuman(), true);
  assert.equal(session.showHumanInput, false);
  assert.deepEqual(calls[1].request.human_input, { action: 'cancel', values: {} });
  calls[1].callbacks.onEvent({ type: 'error', code: 'HITL_EXPIRED', message: '过期' });
  assert.equal(session.humanInput, null);
  assert.equal(session.showHumanInput, false);
  session.retry(session.turns[1].id);
  assert.equal(calls[2].request.resume_token, undefined);
  assert.equal(calls[2].request.human_input, undefined);
});

test('network failure keeps a usable card instead of leaving enabled buttons without a capability', () => {
  const { session, calls } = setup();
  session.submitHuman({ origin: '人民广场' });
  calls[1].callbacks.onError(new Error('网络中断'));
  assert.equal(session.showHumanInput, true);
  assert.equal(session.humanInput?.resume_token, 'a'.repeat(43));
  assert.equal(session.submitHuman({ origin: '人民广场' }), true);
  assert.equal(calls[2].request.resume_token, 'a'.repeat(43));
});

test('a new agent question appears after the resumed turn completes, without reopening the submitted card', () => {
  const { session, calls } = setup();
  session.submitHuman({ origin: '人民广场' });
  assert.equal(session.showHumanInput, false);
  calls[1].callbacks.onEvent({ type: 'answer_delta', content: '还需要确认游玩节奏' });
  calls[1].callbacks.onEvent({ type: 'input_required', question: '确认节奏', fields: ['pace'], resume_token: 'b'.repeat(43),
    card: { ...card, fields: [card.fields[1]] } });
  assert.equal(session.showHumanInput, false);
  calls[1].callbacks.onEvent({ type: 'done' });
  assert.equal(session.showHumanInput, true);
  assert.equal(session.humanInput?.resume_token, 'b'.repeat(43));
});
