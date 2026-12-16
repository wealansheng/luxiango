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
export interface HumanRequest { question: string; fields: string[]; resume_token: string; card?: HumanCard }
export interface Source { id: string; title: string; url: string; site_name: string; published_at?: string; retrieved_at: string }
export interface RoutePoint { name: string; address: string; latitude: number; longitude: number }
export interface RouteData {
  origin: RoutePoint; destination: RoutePoint;
  preference: 'recommended' | 'fewer_transfers' | 'less_walking' | 'fastest';
  duration_seconds: number; walking_distance_meters: number | null; transfers: number; lines: string[];
}
export interface ChatRequest { messages: Message[]; message: string; resume_token?: string; human_input?: HumanSubmission; conversation_id?: string; client_message_id?: string; client_request_id?: string }
export type ChatEvent =
  | { type: 'answer_delta'; content: string }
  | { type: 'status'; stage: 'web_search' | 'answer'; message: string }
  | { type: 'sources'; sources: Source[] }
  | { type: 'route'; route: RouteData }
  | ({ type: 'input_required' } & HumanRequest)
  | { type: 'done' }
  | { type: 'error'; code: string; message: string };
export interface StreamCallbacks {
  onEvent(event: ChatEvent): void;
  onError(error: Error): void;
}
export interface StreamHandle { abort(): void }
export type ChatTransport = (request: ChatRequest, callbacks: StreamCallbacks) => StreamHandle;
