export interface Message { role: 'user' | 'assistant'; content: string }
export interface RequestLocation { latitude: number; longitude: number; coordinate_system: 'wgs84'; accuracy_meters: number; captured_at: number }
export type HumanValues = Record<string, string | string[]>;
export interface HumanSubmission { action: 'submit' | 'cancel'; values: HumanValues; custom_values?: Record<string, string> }
export interface HumanOption { value: string; label: string; description?: string }
interface HumanFieldBase { key: string; label: string; required: boolean; visible_when?: { field: string; value: string } }
export type HumanField = HumanFieldBase & (
  | { type: 'text'; placeholder?: string; max_length: number; default: string }
  | { type: 'single_select'; options: HumanOption[]; default: string }
  | { type: 'multi_select'; options: HumanOption[]; default: string[] }
);
export interface HumanCard { title: string; fields: HumanField[]; submit_label: string; cancel_label: string }
export interface HumanRequest { question: string; fields: string[]; resume_token: string; card?: HumanCard }
export interface RoutePoint { name: string; address: string; latitude: number; longitude: number }
export interface RouteData {
  origin: RoutePoint; destination: RoutePoint;
  preference: 'recommended' | 'fewer_transfers' | 'less_walking' | 'fastest';
  duration_seconds: number; walking_distance_meters: number | null; transfers: number; lines: string[];
}
export interface ChatRequest { messages: Message[]; message: string; location?: RequestLocation; resume_token?: string; human_input?: HumanSubmission; conversation_id?: string; client_message_id?: string; client_request_id?: string }
export type ChatEvent =
  | { type: 'answer_delta'; content: string }
  | { type: 'status'; stage: 'answer'; message: string }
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
