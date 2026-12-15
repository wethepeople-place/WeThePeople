import { fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';

import UserMenu from '../components/UserMenu';
import AccountPage from '../pages/AccountPage';

const authedFetch = vi.fn(async (input: string) => {
  const url = String(input);
  const payload = url.includes('/auth/watchlist')
    ? { items: [] }
    : url.includes('/auth/api-keys')
      ? []
      : url.includes('/auth/personalization')
        ? { zip_code: '21136', home_state: 'MD', lifestyle_categories: [], current_concern: null }
        : { zip_code: '21136', digest_opt_in: true, alert_opt_in: true };
  return { ok: true, json: async () => payload } as Response;
});

const user = {
  id: 42,
  email: 'ilya@example.test',
  display_name: 'Ilya Ripa',
  username: 'ilusha42',
  role: 'free',
  created_at: '2026-01-01T00:00:00Z',
};

vi.mock('../contexts/AuthContext', () => ({
  useAuth: () => ({
    user,
    isAuthenticated: true,
    loading: false,
    logout: vi.fn(),
    refresh: vi.fn(),
    authedFetch,
  }),
}));

vi.mock('../api/messages', () => ({
  getMessageSummary: vi.fn(async () => ({ total_count: 0 })),
}));

describe('personal feed navigation', () => {
  it('links the signed-in user menu to that user\'s posts and videos', () => {
    render(<MemoryRouter><UserMenu /></MemoryRouter>);

    fireEvent.click(screen.getByRole('button', { name: /Ilya Ripa/i }));

    expect(screen.getByRole('link', { name: 'My feed' }).getAttribute('href')).toBe('/?author=42&name=%40ilusha42');
  });

  it('links the account profile card to the same personal feed', async () => {
    render(<MemoryRouter initialEntries={['/account']}><AccountPage /></MemoryRouter>);

    expect((await screen.findByRole('link', { name: 'View my feed' })).getAttribute('href')).toBe('/?author=42&name=%40ilusha42');
  });
});
