export interface Message { role: 'user' | 'assistant'; content: string }
export interface ChatRequest { messages: Message[]; message: string }
export type ChatEvent =
  | { type: 'answer_delta'; content: string }
  | { type: 'done' }
  | { type: 'error'; code: string; message: string };
export interface StreamCallbacks {
  onEvent(event: ChatEvent): void;
  onError(error: Error): void;
}
export interface StreamHandle { abort(): void }
export type ChatTransport = (request: ChatRequest, callbacks: StreamCallbacks) => StreamHandle;
