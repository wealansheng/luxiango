import assert from 'node:assert/strict';
import test from 'node:test';
import { currentLocation, freshLocation } from '../src/platform/location';
import { ChatSession } from '../src/api/session';
import type { ChatRequest, StreamCallbacks, RequestLocation } from '../src/types/chat';

const location = (): RequestLocation => ({ latitude:31.23, longitude:121.47, coordinate_system:'wgs84', accuracy_meters:25, captured_at:Date.now()/1000 });

test('device adapter explicitly requests WGS84 and normalizes result', async () => {
  (globalThis as any).uni = { getLocation(options: any) {
    assert.equal(options.type,'wgs84');
    options.success({ latitude:31.23, longitude:121.47, accuracy:25 });
  }};
  assert.equal(freshLocation(await currentLocation()),true);
  (globalThis as any).uni.getLocation = (options: any) => options.fail({ errMsg:'denied' });
  await assert.rejects(currentLocation(), /输入城市和地点/);
  delete (globalThis as any).uni;
});

test('invalid, stale and future coordinates are rejected', () => {
  for (const changes of [{latitude:NaN},{longitude:181},{captured_at:0},{captured_at:Date.now()/1000+100}]) {
    assert.equal(freshLocation({...location(),...changes}),false);
  }
});

test('location binds to one turn, stays out of history and clears on completion', () => {
  const calls: {request:ChatRequest; callbacks:StreamCallbacks}[] = [];
  const session = new ChatSession((request,callbacks)=>{ calls.push({request,callbacks}); return {abort(){}}; });
  const point = location();
  session.send('查询我附近的站点',point);
  point.latitude = 0;
  assert.equal(calls[0].request.location?.latitude,31.23);
  calls[0].callbacks.onEvent({type:'answer_delta',content:'附近有测试站'});
  calls[0].callbacks.onEvent({type:'done'});
  assert.equal(session.turns[0].location,undefined);
  session.send('上海人民广场附近');
  assert.equal(calls[1].request.location,undefined);
  assert.ok(calls[1].request.messages.every(message => !('location' in message)));
});

test('expired location cannot be silently replayed on retry', () => {
  let count = 0;
  const session = new ChatSession(()=>{count++; return {abort(){}};});
  session.send('附近', {...location(),captured_at:0});
  assert.equal(count,0);
  assert.match(session.turns[0].error,/位置已过期/);
  session.retry(session.turns[0].id);
  assert.equal(count,0);
});
