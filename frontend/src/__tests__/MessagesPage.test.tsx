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
  getMessageUser: vi.fn(),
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
  getConversation: vi.fn(),
  getMessagePreferences: vi.fn(async () => ({ policy: 'requests' })),
  getMessageUser: mocks.getMessageUser,
  listConversations: vi.fn(async () => ({ items: [], unread_count: 0 })),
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
});
