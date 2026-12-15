import { getApiBaseUrl } from './client';

export type MessagePolicy = 'everyone' | 'requests' | 'following' | 'nobody';

export interface BasicMessageUser {
  id: number;
  username: string;
  display_name: string;
}

export interface MessageUser extends BasicMessageUser {
  can_message: boolean;
  message_delivery: 'direct' | 'request' | 'unavailable';
  conversation_id: number | null;
}

export interface DirectMessage {
  id: number;
  conversation_id: number;
  sender_id: number;
  client_message_id: string;
  body: string;
  created_at: string;
}

export interface ConversationSummary {
  id: number;
  status: 'pending' | 'accepted' | 'declined';
  request_direction: 'incoming' | 'outgoing' | null;
  other_user: BasicMessageUser;
  last_message: DirectMessage | null;
  unread_count: number;
  blocked: boolean;
  can_send: boolean;
  created_at: string;
  last_message_at: string;
}

export interface ConversationList {
  items: ConversationSummary[];
  unread_count: number;
}

export interface ConversationDetail {
  conversation: ConversationSummary;
  messages: DirectMessage[];
  has_more: boolean;
}

type AuthedFetch = (input: RequestInfo, init?: RequestInit) => Promise<Response>;

const API = getApiBaseUrl();

async function json<T>(fetcher: AuthedFetch, path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers || {});
  if (init.body && !headers.has('Content-Type')) headers.set('Content-Type', 'application/json');
  const response = await fetcher(`${API}${path}`, { ...init, headers });
  if (!response.ok) {
    const payload = await response.json().catch(() => ({ detail: response.statusText }));
    throw new Error(typeof payload?.detail === 'string' ? payload.detail : 'Messaging request failed');
  }
  return response.json();
}

export function listConversations(fetcher: AuthedFetch, view: 'inbox' | 'requests' = 'inbox') {
  return json<ConversationList>(fetcher, `/messages?view=${view}`);
}

export function getMessageSummary(fetcher: AuthedFetch) {
  return json<{ unread_count: number; request_count: number; total_count: number }>(fetcher, '/messages/summary');
}

export function getConversation(fetcher: AuthedFetch, conversationId: number) {
  return json<ConversationDetail>(fetcher, `/messages/${conversationId}`);
}

export function searchMessageUsers(fetcher: AuthedFetch, query: string) {
  return json<{ items: MessageUser[] }>(fetcher, `/messages/users?q=${encodeURIComponent(query)}`);
}

export function getMessageUser(fetcher: AuthedFetch, userId: number) {
  return json<MessageUser>(fetcher, `/messages/users/${userId}`);
}

export function newMessagePath(userId: number, displayName?: string) {
  const params = new URLSearchParams({ new: String(userId) });
  const label = displayName?.trim();
  if (label) params.set('name', label);
  return `/messages?${params.toString()}`;
}

export function startConversation(fetcher: AuthedFetch, recipientId: number, body: string, clientMessageId: string) {
  return json<ConversationSummary>(fetcher, '/messages', {
    method: 'POST',
    body: JSON.stringify({ recipient_id: recipientId, body, client_message_id: clientMessageId }),
  });
}

export function sendDirectMessage(fetcher: AuthedFetch, conversationId: number, body: string, clientMessageId: string) {
  return json<DirectMessage>(fetcher, `/messages/${conversationId}/messages`, {
    method: 'POST',
    body: JSON.stringify({ body, client_message_id: clientMessageId }),
  });
}

export function acceptMessageRequest(fetcher: AuthedFetch, conversationId: number) {
  return json<ConversationSummary>(fetcher, `/messages/${conversationId}/accept`, { method: 'POST' });
}

export function declineMessageRequest(fetcher: AuthedFetch, conversationId: number) {
  return json<{ status: 'declined' }>(fetcher, `/messages/${conversationId}/decline`, { method: 'POST' });
}

export function markConversationRead(fetcher: AuthedFetch, conversationId: number, lastReadMessageId?: number) {
  return json<{ status: 'read'; last_read_message_id: number | null }>(fetcher, `/messages/${conversationId}/read`, {
    method: 'POST',
    body: JSON.stringify({ last_read_message_id: lastReadMessageId ?? null }),
  });
}

export function reportDirectMessage(fetcher: AuthedFetch, conversationId: number, messageId: number, reason: string, details?: string) {
  return json<{ status: 'received' }>(fetcher, `/messages/${conversationId}/reports`, {
    method: 'POST',
    body: JSON.stringify({ message_id: messageId, reason, ...(details ? { details } : {}) }),
  });
}

export function blockMessageUser(fetcher: AuthedFetch, userId: number) {
  return json<{ status: 'blocked' }>(fetcher, `/discussions/blocks/${userId}`, { method: 'POST' });
}

export function getMessagePreferences(fetcher: AuthedFetch) {
  return json<{ policy: MessagePolicy }>(fetcher, '/messages/preferences');
}

export function updateMessagePreferences(fetcher: AuthedFetch, policy: MessagePolicy) {
  return json<{ policy: MessagePolicy }>(fetcher, '/messages/preferences', {
    method: 'PUT',
    body: JSON.stringify({ policy }),
  });
}

export async function openMessagingSocket(fetcher: AuthedFetch, onEvent: (event: unknown) => void) {
  const ticket = await json<{ ticket: string }>(fetcher, '/messages/ws-ticket', { method: 'POST' });
  const base = new URL(API, window.location.origin);
  base.protocol = base.protocol === 'https:' ? 'wss:' : 'ws:';
  base.pathname = `${base.pathname.replace(/\/$/, '')}/messages/ws`;
  base.search = new URLSearchParams({ ticket: ticket.ticket }).toString();
  const socket = new WebSocket(base.toString());
  socket.addEventListener('message', (message) => {
    try { onEvent(JSON.parse(message.data)); } catch { /* Ignore malformed delivery hints. */ }
  });
  return socket;
}

export function newClientMessageId() {
  return typeof crypto !== 'undefined' && 'randomUUID' in crypto
    ? crypto.randomUUID()
    : `${Date.now()}-${Math.random().toString(36).slice(2)}`;
}



