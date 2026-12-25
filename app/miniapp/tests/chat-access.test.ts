import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { runInNewContext } from 'node:vm';
import test from 'node:test';
import { compileScript, parse } from '@vue/compiler-sfc';
import ts from 'typescript';
import * as vue from 'vue';
import { ChatSession } from '../src/api/session';
import { wechatTopInset } from '../src/platform/navigation';

class ApiError extends Error {
  constructor(public status: number, message = '需要登录') { super(message); }
}

const compiled = new Map<string, string>();
function pageCode(name: string) {
  if (!compiled.has(name)) {
    const filename = resolve(__dirname, `../src/pages/${name}/index.vue`);
    const { descriptor } = parse(readFileSync(filename, 'utf8'), { filename });
    const script = compileScript(descriptor, { id: `access-test-${name}` }).content;
    compiled.set(name, ts.transpileModule(script, { compilerOptions: {
      module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020, esModuleInterop: true,
    } }).outputText);
  }
  return compiled.get(name)!;
}

function setup(name = 'chat') {
  const events: { type: string; value?: unknown }[] = [];
  const hooks: Record<string, (...args: any[]) => unknown> = {};
  let signedIn = false, mustChangePassword = false, failure: Error | undefined;
  const account = vue.reactive({ user: null as null | { id: string; must_change_password: boolean }, csrf: '', wechatEnabled: false });
  const redirect = (value: { url: string }) => { events.push({ type: 'navigate', value: value.url }); };
  const modules: Record<string, unknown> = {
    vue,
    '@dcloudio/uni-app': Object.fromEntries(['onLoad', 'onShow', 'onHide', 'onUnload'].map(key => [key, (callback: (...args: any[]) => unknown) => { hooks[key] = callback; }])),
    '../../api/session': { ChatSession },
    '../../api/account': {
      account, ApiError, apiBase: () => '', isMiniapp: () => false,
      prepareLogin: async () => { events.push({ type: 'prepare' }); },
      restoreAccount: async (shouldRedirect = true) => {
        events.push({ type: 'restore', value: shouldRedirect });
        if (failure) throw failure;
        if (!signedIn) { account.user = null; throw new ApiError(401); }
        account.user = { id: 'user-1', must_change_password: mustChangePassword };
        return account.user;
      },
      requireAccount: () => {
        if (!account.user || account.user.must_change_password) {
          redirect({ url: account.user ? '/pages/account/index' : '/pages/login/index' });
          return false;
        }
        return true;
      },
    },
    '../../api/conversations': {
      createConversation: async () => { events.push({ type: 'create' }); return { id: 'conversation-1' }; },
      getConversation: async (id: string, shouldRedirect = true) => {
        events.push({ type: 'conversation', value: shouldRedirect });
        if (!signedIn) throw new ApiError(401);
        return { conversation: { id }, turns: [], pending_input: {} };
      },
    },
    '../../platform/stream': {
      openChatStream: (request: unknown) => { events.push({ type: 'stream', value: request }); return { abort() {} }; },
    },
    '../../platform/location': {
      currentLocation: async () => { events.push({ type: 'location' }); throw new Error('定位不可用'); },
    },
    '../../platform/navigation': { wechatTopInset },
    '../../api/human': { cardFor: () => ({ fields: [] }) },
  };
  const module = { exports: {} as any };
  const page = runInNewContext(pageCode(name) + '\nmodule.exports.default;', {
    module, exports: module.exports, console, setTimeout, clearTimeout,
    require: (id: string) => {
      if (id.endsWith('.vue')) return { __esModule: true, default: {} };
      if (!(id in modules)) throw new Error(`Unexpected dependency: ${id}`);
      return modules[id];
    },
    uni: {
      navigateTo: redirect, reLaunch: redirect,
      navigateBack: () => { events.push({ type: 'back' }); },
      getWindowInfo: () => ({}), getMenuButtonBoundingClientRect: () => undefined,
    },
  }).setup({}, { expose() {} });
  return {
    page, events, hooks,
    authorize(changePassword = false) { signedIn = true; mustChangePassword = changePassword; },
    expire() { signedIn = false; },
    fail(error: Error) { failure = error; },
  };
}

test('guest homepage opens and resumes without login requests or navigation', async () => {
  const { page, hooks, events } = setup();
  await hooks.onLoad({});
  await hooks.onShow();
  assert.equal(page.preparing.value, false);
  assert.equal(page.pageError.value, '');
  assert.deepEqual(events, []);
});

test('an empty message does not trigger login', async () => {
  const { page, hooks, events } = setup();
  await hooks.onLoad({});
  await page.send();
  assert.deepEqual(events, []);
});

test('guest send opens login while keeping the draft and creating no conversation', async () => {
  const { page, hooks, events } = setup();
  await hooks.onLoad({});
  page.draft.value = '人民广场到虹桥';
  await page.send();
  assert.deepEqual(events, [
    { type: 'restore', value: false },
    { type: 'navigate', value: '/pages/login/index?return_to=chat' },
  ]);
  assert.equal(page.draft.value, '人民广场到虹桥');
  assert.equal(page.session.turns.length, 0);
  assert.equal(page.pageError.value, '');
});

test('a guest suggestion is kept as a draft and repeated taps open login once', async () => {
  const { page, hooks, events } = setup();
  await hooks.onLoad({});
  await Promise.all([page.send('查询上海 71 路公交'), page.send('其他问题')]);
  assert.equal(page.draft.value, '查询上海 71 路公交');
  assert.equal(events.filter(event => event.type === 'navigate').length, 1);
});

test('valid existing login is restored on send and streams the message without a login page', async () => {
  const app = setup();
  await app.hooks.onLoad({});
  app.authorize();
  app.page.draft.value = '查询上海 71 路公交';
  await app.page.send();
  assert.deepEqual(app.events.map(event => event.type), ['restore', 'create', 'stream']);
  assert.equal(app.page.session.conversationId, 'conversation-1');
  assert.equal(app.page.session.turns[0].user, '查询上海 71 路公交');
  assert.equal(app.page.draft.value, '');
});

test('an authentication network failure preserves the draft and does not misreport logout', async () => {
  const app = setup();
  await app.hooks.onLoad({});
  app.fail(new Error('网络连接失败'));
  app.page.draft.value = '查询路线';
  await app.page.send();
  assert.equal(app.page.pageError.value, '网络连接失败');
  assert.equal(app.page.draft.value, '查询路线');
  assert.deepEqual(app.events.map(event => event.type), ['restore']);
});

test('guest nearby query requires login before requesting device location', async () => {
  const { page, hooks, events } = setup();
  await hooks.onLoad({});
  await page.locateNearby();
  assert.deepEqual(events.map(event => event.type), ['restore', 'navigate']);
});

test('retry and human confirmation also require a current login', async () => {
  for (const action of ['retry', 'submitHuman', 'cancelHuman']) {
    const { page, hooks, events } = setup();
    await hooks.onLoad({});
    await page[action](action === 'retry' ? 1 : {});
    assert.deepEqual(events.map(event => event.type), ['restore', 'navigate']);
  }
});

test('expired private conversation returns to guest homepage and prompts only on next send', async () => {
  const app = setup();
  app.authorize();
  await app.hooks.onLoad({ conversation_id: 'saved-conversation' });
  assert.equal(app.page.session.conversationId, 'saved-conversation');
  app.expire();
  app.events.length = 0;
  await app.hooks.onShow();
  assert.deepEqual(app.events, [{ type: 'conversation', value: false }]);
  assert.equal(app.page.session.conversationId, '');
  assert.equal(app.page.pageError.value, '');
  await app.page.send('新的需求');
  assert.equal(app.events.at(-1)?.type, 'navigate');
});

test('mandatory password change still blocks sending', async () => {
  const app = setup();
  await app.hooks.onLoad({});
  app.authorize(true);
  await app.page.send('查询路线');
  assert.deepEqual(app.events.map(event => event.type), ['restore', 'navigate']);
  assert.equal(app.events.at(-1)?.value, '/pages/account/index');
});

test('login opened from a send returns to the original chat page', async () => {
  const app = setup('login');
  app.authorize();
  await app.hooks.onLoad({ return_to: 'chat' });
  assert.deepEqual(app.events.map(event => event.type), ['prepare', 'restore', 'back']);
});

test('direct login keeps its normal homepage redirect', async () => {
  const app = setup('login');
  app.authorize();
  await app.hooks.onLoad({});
  assert.equal(app.events.at(-1)?.value, '/pages/chat/index');
});
