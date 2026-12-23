import { act, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import MessagesPage from '../pages/MessagesPage';

let resolveRecipient: ((value: {
  id: number;
  username: string;
  display_name: string;
  can_message: boolean;
  message_delivery: 'request';
  conversation_id: null;
}) => void) | null = null;

const mocks = vi.hoisted(() => ({
  authedFetch: vi.fn(),
  getConversation: vi.fn(),
  getMessageUser: vi.fn(),
  listConversations: vi.fn(),
}));

vi.mock('../contexts/AuthContext', () => ({
  useAuth: () => ({
    user: { id: 1, username: 'owner' },
    isAuthenticated: true,
    loading: false,
    authedFetch: mocks.authedFetch,
  }),
}));

vi.mock('../api/messages', () => ({
  acceptMessageRequest: vi.fn(),
  blockMessageUser: vi.fn(),
  declineMessageRequest: vi.fn(),
  getConversation: mocks.getConversation,
  getMessagePreferences: vi.fn(async () => ({ policy: 'requests' })),
  getMessageUser: mocks.getMessageUser,
  listConversations: mocks.listConversations,
  markConversationRead: vi.fn(),
  newClientMessageId: vi.fn(() => 'test-message-id'),
  openMessagingSocket: vi.fn(async () => { throw new Error('socket unavailable in test'); }),
  reportDirectMessage: vi.fn(),
  searchMessageUsers: vi.fn(async () => ({ items: [] })),
  sendDirectMessage: vi.fn(),
  startConversation: vi.fn(),
  updateMessagePreferences: vi.fn(),
}));

describe('MessagesPage recipient compose', () => {
  beforeEach(() => {
    Element.prototype.scrollIntoView = vi.fn();
    resolveRecipient = null;
    mocks.getMessageUser.mockReset();
    mocks.getMessageUser.mockImplementation(() => new Promise((resolve) => {
      resolveRecipient = resolve as typeof resolveRecipient;
    }));
    mocks.getConversation.mockReset();
    mocks.listConversations.mockReset();
    mocks.listConversations.mockResolvedValue({ items: [], unread_count: 0 });
  });

  it('names the selected recipient immediately and keeps their display name above the username', async () => {
    render(
      <MemoryRouter initialEntries={['/messages?new=9&name=Stuart+Hanz']}>
        <MessagesPage />
      </MemoryRouter>,
    );

    expect(screen.getByRole('heading', { name: 'Stuart Hanz' })).toBeTruthy();
    expect(screen.getByRole('heading', { name: 'Opening a message to Stuart Hanz' })).toBeTruthy();
    expect(screen.getByRole('textbox', { name: 'Search members by name or username' })).toBeTruthy();

    await act(async () => {
      resolveRecipient?.({
        id: 9,
        username: 'member',
        display_name: 'Stuart Hanz',
        can_message: true,
        message_delivery: 'request',
        conversation_id: null,
      });
    });

    expect(await screen.findByRole('heading', { name: 'Start a conversation with Stuart Hanz' })).toBeTruthy();
    expect(screen.getAllByText('@member').length).toBeGreaterThan(0);
    expect(screen.getByRole('textbox', { name: 'Message' })).toBeTruthy();
    expect(screen.getByRole('form', { name: 'Message composer' }).className).toContain('shrink-0');
    expect(document.querySelector('main')?.className).toContain('h-[calc(100dvh-44px)]');
    expect(screen.getByLabelText('Stuart Hanz').className).toContain('pb-[calc(4.75rem+env(safe-area-inset-bottom))]');
  });

  it('keeps incoming request actions inside the viewport-constrained conversation panel', async () => {
    const conversation = {
      id: 1,
      status: 'pending',
      request_direction: 'incoming',
      other_user: { id: 9, username: 'ilusha42', display_name: 'Ilusha' },
      last_message: {
        id: 17,
        conversation_id: 1,
        sender_id: 9,
        client_message_id: 'incoming-17',
        body: 'Hey',
        created_at: '2026-12-21T12:00:00Z',
      },
      unread_count: 0,
      blocked: false,
      can_send: false,
      created_at: '2026-12-21T12:00:00Z',
      last_message_at: '2026-12-21T12:00:00Z',
    } as const;
    mocks.listConversations.mockResolvedValue({ items: [conversation], unread_count: 0 });
    mocks.getConversation.mockResolvedValue({
      conversation,
      messages: [conversation.last_message],
      has_more: false,
    });

    render(
      <MemoryRouter initialEntries={['/messages?view=requests&conversation=1']}>
        <MessagesPage />
      </MemoryRouter>,
    );

    const actions = await screen.findByTestId('message-request-actions');
    expect(screen.getByRole('button', { name: 'Accept' })).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Decline' })).toBeTruthy();
    expect(actions.className).toContain('shrink-0');

    const main = document.querySelector('main');
    expect(main?.className).toContain('sm:h-[calc(100dvh-52px)]');
    expect(main?.className).not.toContain('sm:h-auto');
    const panel = main?.firstElementChild;
    expect(panel?.className).toContain('flex-1');
    expect(panel?.className).not.toContain('sm:min-h-[720px]');
  });
});
