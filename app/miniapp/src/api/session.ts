import type { ChatTransport, HumanRequest, HumanSubmission, HumanValues, Message, RouteData, StreamHandle, RequestLocation } from '../types/chat';
import { freshLocation } from '../platform/location';
import { cardFor, humanSummary, submittedValues, submittedCustomValues, validateValues } from './human';
import { uuid } from './ids';
import type { ConversationDetail } from './conversations';
import { rememberRoute } from './route';

export interface Turn {
  id: number;
  user: string;
  assistant: string;
  status: 'streaming' | 'complete' | 'failed';
  error: string;
  history: Message[];
  resumeToken?: string;
  humanSubmission?: HumanSubmission;
  stage: string;
  clientMessageId?: string;
  route?: RouteData;
  routes: RouteData[];
  location?: RequestLocation;
}

/** Page-local history and opaque resume capabilities; failed turns stay out of prompts. */
export class ChatSession {
  conversationId = '';
  turns: Turn[] = [];
  busy = false;
  waitingFields: string[] = [];
  humanInput: HumanRequest | null = null;
  humanError = '';
  private pendingResumeToken: string | undefined;
  private sequence = 0;
  private generation = 0;
  private activeId: number | null = null;
  private handle: StreamHandle | null = null;

  constructor(private readonly transport: ChatTransport) {}

  // 发出回复后立即收起卡片；保留数据供校验失败时恢复，不占用聊天区域。
  get showHumanInput(): boolean { return this.humanInput !== null && !this.busy; }

  send(text: string, location?: RequestLocation): boolean {
    return this.sendTurn(text, undefined, location);
  }

  submitHuman(values: HumanValues, custom: Record<string, string> = {}): boolean {
    if (this.busy || !this.humanInput || !this.pendingResumeToken) return false;
    const card = cardFor(this.humanInput);
    const errors = validateValues(card, values, custom);
    if (Object.keys(errors).length) { this.humanError = Object.values(errors)[0]; return false; }
    const submitted = submittedValues(card, values);
    const customValues = submittedCustomValues(card, values, custom);
    return this.sendTurn(humanSummary(card, submitted, customValues), this.humanInput.card ? { action: 'submit', values: submitted,
      ...(Object.keys(customValues).length ? { custom_values: customValues } : {}) } : undefined);
  }

  cancelHuman(): boolean {
    if (this.busy || !this.humanInput || !this.pendingResumeToken) return false;
    return this.sendTurn('取消', this.humanInput.card ? { action: 'cancel', values: {} } : undefined);
  }

  private sendTurn(text: string, submission?: HumanSubmission, location?: RequestLocation): boolean {
    if (this.busy || !text.trim()) return false;
    const history: Message[] = this.turns.filter(turn => turn.status === 'complete').flatMap(turn => [
      { role: 'user' as const, content: turn.user },
      { role: 'assistant' as const, content: turn.assistant },
    ]);
    const turn: Turn = { id: ++this.sequence, user: text.trim(), assistant: '', status: 'streaming', error: '', history,
      resumeToken: this.pendingResumeToken, humanSubmission: submission, stage: '', routes: [], location: location ? { ...location } : undefined };
    this.turns.push(turn);
    this.run(turn.id);
    return true;
  }

  retry(id: number): void {
    const turn = this.turns[this.turns.length - 1];
    if (!this.busy && turn?.id === id && turn.status === 'failed') this.run(id);
  }

  reset(): void {
    this.dispose();
    this.turns = [];
    this.pendingResumeToken = undefined;
    this.waitingFields = [];
    this.humanInput = null;
    this.humanError = '';
    this.conversationId = '';
  }

  restore(detail: ConversationDetail): void {
    this.reset(); this.conversationId = detail.conversation.id;
    this.turns = detail.turns.map((saved, index) => ({ id: index + 1, clientMessageId: saved.client_message_id, user: saved.user_text, assistant: saved.assistant_text,
      status: ['complete','waiting_input'].includes(saved.status) ? 'complete' : 'failed', error: saved.error_message || (saved.status === 'streaming' ? '这条回复仍在执行，请稍后刷新。' : ''), history: [], stage: '',
      route: saved.artifacts.route, routes: saved.artifacts.routes ?? (saved.artifacts.route ? [saved.artifacts.route] : []) }));
    this.sequence = this.turns.length;
    if ('resume_token' in detail.pending_input && detail.pending_input.resume_token) {
      this.humanInput = detail.pending_input as HumanRequest; this.pendingResumeToken = this.humanInput.resume_token; this.waitingFields = [...this.humanInput.fields];
      const last = this.turns[this.turns.length - 1]; const saved = detail.turns[detail.turns.length - 1];
      if (last?.status === 'failed' && saved?.human_submission) { last.resumeToken = this.humanInput.resume_token; last.humanSubmission = saved.human_submission; }
    }
  }

  dispose(): void {
    this.generation++;
    const current = this.turns.find(turn => turn.id === this.activeId);
    this.activeId = null;
    this.busy = false;
    this.handle?.abort();
    this.handle = null;
    if (current?.status === 'streaming') {
      current.status = 'failed';
      current.error = '回复已中断，你可以重新发送。';
    }
  }

  private run(id: number): void {
    const generation = ++this.generation;
    const turn = this.turns.find(item => item.id === id)!;
    if (turn.location && !freshLocation(turn.location)) {
      turn.error = '位置已过期，请重新点击定位查附近，或输入城市和地点。';
      turn.status = 'failed';
      return;
    }
    turn.assistant = '';
    turn.error = '';
    turn.status = 'streaming';
    turn.stage = '';
    turn.route = undefined;
    turn.routes = [];
    this.busy = true;
    this.activeId = id;
    const previousInput = this.humanInput;
    let nextInput = false;
    this.pendingResumeToken = undefined;
    this.humanError = '';
    if (!turn.resumeToken) { this.waitingFields = []; this.humanInput = null; }
    const fail = (message: string) => {
      if (this.activeId !== id || this.generation !== generation) return;
      turn.status = 'failed';
      turn.stage = '';
      turn.error = message;
      this.busy = false;
      this.activeId = null;
      if (previousInput && this.humanInput === previousInput && !this.pendingResumeToken) {
        this.pendingResumeToken = previousInput.resume_token;
        this.waitingFields = [...previousInput.fields];
      }
    };
    try {
      if (this.conversationId && !turn.clientMessageId) turn.clientMessageId = uuid();
      this.handle = this.transport({ messages: this.conversationId ? [] : turn.history, message: turn.user,
        ...(turn.location ? { location: turn.location } : {}),
        ...(this.conversationId ? { conversation_id: this.conversationId, client_message_id: turn.clientMessageId, client_request_id: uuid() } : {}),
        ...(turn.resumeToken ? { resume_token: turn.resumeToken } : {}),
        ...(turn.humanSubmission ? { human_input: turn.humanSubmission } : {}) }, {
        onEvent: event => {
          if (this.activeId !== id || this.generation !== generation) return;
          if (event.type === 'answer_delta') turn.assistant += event.content;
          else if (event.type === 'status') turn.stage = event.message;
          else if (event.type === 'route') {
            turn.route = event.route;
            turn.routes = rememberRoute(turn.routes, event.route);
          }
          else if (event.type === 'input_required') {
            this.pendingResumeToken = event.resume_token;
            this.waitingFields = [...event.fields];
            this.humanInput = { question: event.question, fields: event.fields, resume_token: event.resume_token, card: event.card };
            nextInput = true;
          } else if (event.type === 'error') {
            if (event.code === 'HITL_VALIDATION' && previousInput) {
              this.humanInput = previousInput;
              this.pendingResumeToken = previousInput.resume_token;
              this.waitingFields = [...previousInput.fields];
              this.humanError = event.message;
            } else if (turn.resumeToken || event.code === 'HITL_EXPIRED') {
              turn.resumeToken = undefined;
              turn.humanSubmission = undefined;
              this.pendingResumeToken = undefined;
              this.waitingFields = [];
              this.humanInput = null;
            }
            fail(event.message);
          }
          else if (!turn.assistant) fail('没有收到有效回复，请重试。');
          else {
            turn.status = 'complete'; turn.stage = ''; this.busy = false; this.activeId = null;
            turn.location = undefined;
            if (!nextInput) { this.humanInput = null; this.waitingFields = []; this.pendingResumeToken = undefined; }
          }
        },
        onError: error => fail(error.message),
      });
    } catch (error) {
      fail(error instanceof Error ? error.message : '消息发送失败，请重试。');
    }
  }
}
