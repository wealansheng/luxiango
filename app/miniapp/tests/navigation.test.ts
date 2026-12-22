import assert from 'node:assert/strict';
import test from 'node:test';
import { wechatTopInset } from '../src/platform/navigation';

test('custom header clears the status bar and native WeChat menu on different devices', () => {
  assert.equal(wechatTopInset({ statusBarHeight: 20 }, { top: 24, bottom: 56, height: 32 }), 64);
  assert.equal(wechatTopInset({ statusBarHeight: 47 }, { top: 51, bottom: 83, height: 32 }), 91);
  assert.equal(wechatTopInset({ statusBarHeight: 20, safeAreaInsets: { top: 44 } }, { top: 48, bottom: 80, height: 32 }), 88);
});

test('missing or invalid menu measurements reserve a full native navigation row', () => {
  assert.equal(wechatTopInset({ statusBarHeight: 47 }), 91);
  assert.equal(wechatTopInset({ statusBarHeight: 47 }, { top: 0, bottom: 0, height: 0 }), 91);
  assert.equal(wechatTopInset({ statusBarHeight: 47 }, { top: 51, bottom: NaN, height: 32 }), 91);
  assert.equal(wechatTopInset({ statusBarHeight: NaN }), 64);
  assert.equal(wechatTopInset({}), 64);
});
