export interface Message { role: 'user' | 'assistant'; content: string }
export type HumanValues = Record<string, string | string[]>;
export interface HumanSubmission { action: 'submit' | 'cancel'; values: HumanValues }
export interface HumanOption { value: string; label: string; description?: string }
interface HumanFieldBase { key: string; label: string; required: boolean; visible_when?: { field: string; value: string } }
export type HumanField = HumanFieldBase & (
  | { type: 'text'; placeholder?: string; max_length: number; default: string }
  | { type: 'single_select'; options: HumanOption[]; default: string }
  | { type: 'multi_select'; options: HumanOption[]; default: string[] }
);
export interface HumanCard { title: string; fields: HumanField[]; submit_label: string; cancel_label: string }
export interface HumanRequest { question: string; fields: ('city' | 'origin' | 'destination')[]; resume_token: string; card?: HumanCard }
export interface ChatRequest { messages: Message[]; message: string; resume_token?: string; human_input?: HumanSubmission }
export type ChatEvent =
  | { type: 'answer_delta'; content: string }
  | ({ type: 'input_required' } & HumanRequest)
  | { type: 'done' }
  | { type: 'error'; code: string; message: string };
export interface StreamCallbacks {
  onEvent(event: ChatEvent): void;
  onError(error: Error): void;
}
export interface StreamHandle { abort(): void }
export type ChatTransport = (request: ChatRequest, callbacks: StreamCallbacks) => StreamHandle;
