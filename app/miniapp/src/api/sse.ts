import type { ChatEvent } from '../types/chat';
import { parseHumanCard } from './human';
import { parseSources } from './sources';
import { parseRoute } from './route';

/** Incremental strict UTF-8 decoder, also available in runtimes without TextDecoder. */
export class Utf8Decoder {
  private pending = new Uint8Array(0);

  push(bytes: Uint8Array): string {
    const input = new Uint8Array(this.pending.length + bytes.length);
    input.set(this.pending);
    input.set(bytes, this.pending.length);
    let result = '';
    let i = 0;
    while (i < input.length) {
      const first = input[i];
      let count: number;
      if (first < 0x80) count = 1;
      else if (first >= 0xc2 && first <= 0xdf) count = 2;
      else if (first >= 0xe0 && first <= 0xef) count = 3;
      else if (first >= 0xf0 && first <= 0xf4) count = 4;
      else throw new Error('回复包含无效的文字编码。');
      if (i + count > input.length) break;
      let point = first & (count === 1 ? 0x7f : (1 << (7 - count)) - 1);
      for (let j = 1; j < count; j++) {
        const next = input[i + j];
        if ((next & 0xc0) !== 0x80) throw new Error('回复包含无效的文字编码。');
        point = (point << 6) | (next & 0x3f);
      }
      if ((count === 2 && point < 0x80) || (count === 3 && point < 0x800)
        || (count === 4 && point < 0x10000) || point > 0x10ffff || (point >= 0xd800 && point <= 0xdfff)) {
        throw new Error('回复包含无效的文字编码。');
      }
      result += String.fromCodePoint(point);
      i += count;
    }
    this.pending = input.slice(i);
    return result;
  }

  finish(): void {
    if (this.pending.length) throw new Error('回复文字接收不完整，请重试。');
  }
}

export class SseParser {
  private line = '';
  private event = '';
  private data: string[] = [];
  private previousCr = false;
  private size = 0;

  constructor(private readonly emit: (event: ChatEvent) => void) {}

  push(text: string): void {
    for (const char of text) {
      if (char === '\n' && this.previousCr) { this.previousCr = false; continue; }
      this.previousCr = char === '\r';
      if (++this.size > 131072) throw new Error('单条回复数据过大。');
      if (char !== '\r' && char !== '\n') { this.line += char; continue; }
      const line = this.line;
      this.line = '';
      if (!line) {
        if (this.data.length) this.dispatch();
        this.event = '';
        this.data = [];
        this.size = 0;
      } else if (!line.startsWith(':')) {
        const colon = line.indexOf(':');
        const field = colon < 0 ? line : line.slice(0, colon);
        let value = colon < 0 ? '' : line.slice(colon + 1);
        if (value.startsWith(' ')) value = value.slice(1);
        if (field === 'event') this.event = value;
        if (field === 'data') this.data.push(value);
      }
    }
  }

  finish(): void {
    if (this.line || this.data.length || this.event) throw new Error('回复数据接收不完整，请重试。');
  }

  private dispatch(): void {
    const value = JSON.parse(this.data.join('\n'));
    if (!value || typeof value !== 'object' || Array.isArray(value)) throw new Error('回复格式异常。');
    if (this.event === 'answer_delta' && typeof value.content === 'string') {
      this.emit({ type: 'answer_delta', content: value.content });
    } else if (this.event === 'input_required' && typeof value.question === 'string'
      && typeof value.resume_token === 'string' && /^[A-Za-z0-9_-]{43}$/.test(value.resume_token)
      && Array.isArray(value.fields) && value.fields.length > 0 && value.fields.length <= 8
      && new Set(value.fields).size === value.fields.length
      && value.fields.every((field: unknown) => typeof field === 'string' && /^[a-z][a-z0-9_]{0,39}$/.test(field)
        && !['constructor', 'prototype'].includes(field))) {
      this.emit({ type: 'input_required', question: value.question, fields: value.fields, resume_token: value.resume_token,
        ...(value.card === undefined ? {} : { card: parseHumanCard(value.card) }) });
    } else if (this.event === 'status' && ['web_search', 'answer'].includes(value.stage)
      && typeof value.message === 'string' && value.message.length <= 160) {
      this.emit({ type: 'status', stage: value.stage, message: value.message });
    } else if (this.event === 'sources') {
      this.emit({ type: 'sources', sources: parseSources(value.sources) });
    } else if (this.event === 'route') {
      this.emit({ type: 'route', route: parseRoute(value) });
    } else if (this.event === 'done' && Object.keys(value).length === 0) {
      this.emit({ type: 'done' });
    } else if (this.event === 'error' && typeof value.code === 'string' && typeof value.message === 'string') {
      this.emit({ type: 'error', code: value.code, message: value.message });
    } else throw new Error('回复格式异常。');
  }
}
