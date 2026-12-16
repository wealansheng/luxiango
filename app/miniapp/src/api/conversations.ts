import { request } from './account';
import type { HumanRequest, HumanSubmission, RouteData, Source } from '../types/chat';
export interface Conversation { id: string; title: string; updated_at: string }
export interface SavedTurn { id: string; client_message_id: string; user_text: string; assistant_text: string; status: string; error_message: string; human_submission?: HumanSubmission; artifacts: { sources?: { sources: Source[] }; route?: RouteData; input_required?: HumanRequest } }
export interface ConversationDetail { conversation: Conversation; turns: SavedTurn[]; pending_input: HumanRequest | Record<string, never> }
export function listConversations(page = 1, q = '') { return request<{ items: Conversation[]; total: number }>(`/conversations?page=${page}&size=20&q=${encodeURIComponent(q)}`); }
export function createConversation() { return request<{ id: string }>('/conversations', 'POST', { title: '新对话' }); }
export function getConversation(id: string) { return request<ConversationDetail>('/conversations/' + encodeURIComponent(id)); }
export function renameConversation(id: string, title: string) { return request('/conversations/' + encodeURIComponent(id), 'PUT', { title }); }
export function deleteConversation(id: string) { return request('/conversations/' + encodeURIComponent(id), 'DELETE'); }
