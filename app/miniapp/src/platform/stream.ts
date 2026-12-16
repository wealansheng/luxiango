import { SseParser, Utf8Decoder } from '../api/sse';
import type { ChatRequest, ChatTransport, StreamCallbacks, StreamHandle } from '../types/chat';
import { account, authHeaders, clearAccount } from '../api/account';

interface NativeResponse { statusCode: number; header: Record<string, string>; data: ArrayBuffer }
interface NativeTask {
  abort(): void;
  onHeadersReceived(callback: (value: { statusCode: number; header: Record<string, string> }) => void): void;
  onChunkReceived(callback: (value: { data: ArrayBuffer }) => void): void;
}
declare const wx: {
  request(options: {
    url: string; method: 'POST'; data: ChatRequest; header: Record<string, string>;
    enableChunked: true; responseType: 'arraybuffer'; timeout: number;
    success(response: NativeResponse): void; fail(error: { errMsg: string }): void;
  }): NativeTask;
};

function contentType(headers: Record<string, string>): string {
  return Object.entries(headers).find(([key]) => key.toLowerCase() === 'content-type')?.[1] || '';
}

function reader(callbacks: StreamCallbacks) {
  let terminal = false;
  let failed = false;
  const decoder = new Utf8Decoder();
  const parser = new SseParser(event => {
    if (terminal || failed) return;
    if (event.type === 'done' || event.type === 'error') terminal = true;
    callbacks.onEvent(event);
  });
  return {
    get settled() { return terminal || failed; },
    push(bytes: Uint8Array) { if (!terminal && !failed) parser.push(decoder.push(bytes)); },
    finish() {
      if (terminal || failed) return;
      decoder.finish();
      parser.finish();
      throw new Error('回复连接中断，请重试。');
    },
    fail(error: unknown) {
      if (terminal || failed) return;
      failed = true;
      callbacks.onError(error instanceof Error ? error : new Error('消息发送失败，请重试。'));
    },
  };
}

function httpError(text: string, status: number): Error {
  if (status === 401) { clearAccount(); uni.reLaunch({ url: '/pages/login/index' }); }
  try {
    const value = JSON.parse(text);
    if (typeof value.message === 'string') return new Error(value.message);
  } catch { /* A proxy may return HTML; do not expose it in chat. */ }
  return new Error(status === 413 ? '消息过长，请缩短后发送。' : `服务暂时不可用（${status}），请稍后重试。`);
}

function nativeStream(url: string, payload: ChatRequest, callbacks: StreamCallbacks): StreamHandle {
  const stream = reader(callbacks);
  let status = 0;
  let type = '';
  let chunks = 0;
  let errorText = '';
  const errorDecoder = new Utf8Decoder();
  const process = (buffer: ArrayBuffer) => {
    if (status === 200 && type.toLowerCase().startsWith('text/event-stream')) stream.push(new Uint8Array(buffer));
    else if (errorText.length < 4096) errorText += errorDecoder.push(new Uint8Array(buffer).slice(0, 4096));
  };
  const task = wx.request({
    url, method: 'POST', data: payload, enableChunked: true, responseType: 'arraybuffer', timeout: 140000,
    header: { 'Content-Type': 'application/json', Accept: 'text/event-stream', ...authHeaders() },
    success(response) {
      try {
        status = response.statusCode;
        type = contentType(response.header);
        if (!chunks && response.data) process(response.data);
        if (status !== 200) throw httpError(errorText, status);
        if (!type.toLowerCase().startsWith('text/event-stream')) throw new Error('服务未返回流式回复。');
        stream.finish();
      } catch (error) { stream.fail(error); }
    },
    fail() { stream.fail(new Error('连接中断或请求超时，请检查网络后重试。')); },
  });
  if (typeof task.onChunkReceived !== 'function' || typeof task.onHeadersReceived !== 'function') {
    stream.fail(new Error('请升级微信版本后使用聊天功能。'));
    task.abort();
    return task;
  }
  task.onHeadersReceived(response => { status = response.statusCode; type = contentType(response.header); });
  task.onChunkReceived(response => {
    try { chunks++; process(response.data); }
    catch (error) { stream.fail(error); task.abort(); }
  });
  return task;
}

function browserStream(url: string, payload: ChatRequest, callbacks: StreamCallbacks): StreamHandle {
  const controller = new AbortController();
  const stream = reader(callbacks);
  const timer = setTimeout(() => controller.abort(), 140000);
  void (async () => {
    try {
      const response = await fetch(url, { method: 'POST', signal: controller.signal, credentials: 'include',
        headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream', ...(account.csrf ? { 'X-CSRF-Token': account.csrf } : {}) }, body: JSON.stringify(payload) });
      if (!response.ok) throw httpError((await response.text()).slice(0, 4096), response.status);
      if (!response.headers.get('content-type')?.toLowerCase().startsWith('text/event-stream') || !response.body) {
        throw new Error('服务未返回流式回复。');
      }
      const body = response.body.getReader();
      try {
        while (!stream.settled) {
          const chunk = await body.read();
          if (chunk.done) break;
          stream.push(chunk.value);
        }
        stream.finish();
      } finally { await body.cancel().catch(() => undefined); }
    } catch (error) {
      stream.fail(controller.signal.aborted ? new Error('连接已关闭或回复超时，请重试。') : error);
    } finally { clearTimeout(timer); }
  })();
  return { abort: () => controller.abort() };
}

export const openChatStream: ChatTransport = (payload, callbacks) => {
  const configured = import.meta.env.VITE_API_BASE_URL as string | undefined;
  let base = configured || '';
  // #ifdef MP-WEIXIN
  base = configured || 'http://127.0.0.1:8080';
  return nativeStream(`${base.replace(/\/+$/, '')}/api/v1/chat/stream`, payload, callbacks);
  // #endif
  // #ifdef H5
  return browserStream(`${base.replace(/\/+$/, '')}/api/v1/chat/stream`, payload, callbacks);
  // #endif
  throw new Error('当前平台暂不支持聊天。');
};
