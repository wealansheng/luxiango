import type { ChatTransport, Message, StreamHandle } from '../types/chat';

export interface Turn {
  id: number;
  user: string;
  assistant: string;
  status: 'streaming' | 'complete' | 'failed';
  error: string;
  history: Message[];
}

/** Request-local state: failed and unfinished turns never enter the next prompt. */
export class ChatSession {
  turns: Turn[] = [];
  busy = false;
  private sequence = 0;
  private generation = 0;
  private activeId: number | null = null;
  private handle: StreamHandle | null = null;

  constructor(private readonly transport: ChatTransport) {}

  send(text: string): boolean {
    if (this.busy || !text.trim()) return false;
    const history: Message[] = this.turns.filter(turn => turn.status === 'complete').flatMap(turn => [
      { role: 'user' as const, content: turn.user },
      { role: 'assistant' as const, content: turn.assistant },
    ]);
    const turn: Turn = { id: ++this.sequence, user: text.trim(), assistant: '', status: 'streaming', error: '', history };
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
    turn.assistant = '';
    turn.error = '';
    turn.status = 'streaming';
    this.busy = true;
    this.activeId = id;
    const fail = (message: string) => {
      if (this.activeId !== id || this.generation !== generation) return;
      turn.status = 'failed';
      turn.error = message;
      this.busy = false;
      this.activeId = null;
    };
    try {
      this.handle = this.transport({ messages: turn.history, message: turn.user }, {
        onEvent: event => {
          if (this.activeId !== id || this.generation !== generation) return;
          if (event.type === 'answer_delta') turn.assistant += event.content;
          else if (event.type === 'error') fail(event.message);
          else if (!turn.assistant) fail('没有收到有效回复，请重试。');
          else { turn.status = 'complete'; this.busy = false; this.activeId = null; }
        },
        onError: error => fail(error.message),
      });
    } catch (error) {
      fail(error instanceof Error ? error.message : '消息发送失败，请重试。');
    }
  }
}
