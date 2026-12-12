import { API_BASE, apiClient } from './client';

export type MessagePolicy = 'requests' | 'following' | 'nobody';

export interface MessageUser {
  id: number;
  username: string;
  display_name: string;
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
  other_user: MessageUser;
  last_message: DirectMessage | null;
  unread_count: number;
  blocked: boolean;
  can_send: boolean;
  created_at: string;
  last_message_at: string;
}

export interface ConversationDetail {
  conversation: ConversationSummary;
  messages: DirectMessage[];
  has_more: boolean;
}

export const messagingApi = {
  list(view: 'inbox' | 'requests' = 'inbox') {
    return apiClient.fetchJSON<{ items: ConversationSummary[]; unread_count: number }>(
      `${API_BASE}/messages?view=${view}`,
    );
  },

  summary() {
    return apiClient.fetchJSON<{ unread_count: number; request_count: number; total_count: number }>(
      `${API_BASE}/messages/summary`,
    );
  },

  conversation(id: number, beforeId?: number) {
    const before = beforeId ? `?before_id=${beforeId}` : '';
    return apiClient.fetchJSON<ConversationDetail>(`${API_BASE}/messages/${id}${before}`);
  },

  searchUsers(query: string) {
    return apiClient.fetchJSON<{ items: MessageUser[] }>(
      `${API_BASE}/messages/users?q=${encodeURIComponent(query)}`,
    );
  },

  start(recipientId: number, body: string, clientMessageId: string) {
    return apiClient.fetchJSON<ConversationSummary>(`${API_BASE}/messages`, {
      method: 'POST',
      body: { recipient_id: recipientId, body, client_message_id: clientMessageId },
    });
  },

  send(conversationId: number, body: string, clientMessageId: string) {
    return apiClient.fetchJSON<DirectMessage>(`${API_BASE}/messages/${conversationId}/messages`, {
      method: 'POST',
      body: { body, client_message_id: clientMessageId },
    });
  },

  accept(conversationId: number) {
    return apiClient.fetchJSON<ConversationSummary>(`${API_BASE}/messages/${conversationId}/accept`, {
      method: 'POST',
    });
  },

  decline(conversationId: number) {
    return apiClient.fetchJSON<{ status: 'declined' }>(`${API_BASE}/messages/${conversationId}/decline`, {
      method: 'POST',
    });
  },

  markRead(conversationId: number, lastReadMessageId?: number) {
    return apiClient.fetchJSON<{ status: 'read'; last_read_message_id: number | null }>(
      `${API_BASE}/messages/${conversationId}/read`,
      { method: 'POST', body: { last_read_message_id: lastReadMessageId ?? null } },
    );
  },

  report(conversationId: number, messageId: number, reason: string, details?: string) {
    return apiClient.fetchJSON<{ status: 'received' }>(`${API_BASE}/messages/${conversationId}/reports`, {
      method: 'POST',
      body: { message_id: messageId, reason, ...(details ? { details } : {}) },
    });
  },

  block(userId: number) {
    return apiClient.fetchJSON<{ status: string }>(`${API_BASE}/discussions/blocks/${userId}`, {
      method: 'POST',
    });
  },

  preferences() {
    return apiClient.fetchJSON<{ policy: MessagePolicy }>(`${API_BASE}/messages/preferences`);
  },

  updatePreferences(policy: MessagePolicy) {
    return apiClient.fetchJSON<{ policy: MessagePolicy }>(`${API_BASE}/messages/preferences`, {
      method: 'PUT',
      body: { policy },
    });
  },
};

export function newClientMessageId(): string {
  return `${Date.now()}-${Math.random().toString(36).slice(2)}-${Math.random().toString(36).slice(2)}`;
}

