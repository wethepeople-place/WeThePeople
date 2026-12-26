import { fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, expect, it, vi } from 'vitest';

import UserMenu from '../components/UserMenu';

const authState = vi.hoisted(() => ({ role: 'admin' }));

vi.mock('../contexts/AuthContext', () => ({
  useAuth: () => ({
    user: {
      id: 42,
      email: 'admin@example.test',
      display_name: 'Mobile Admin',
      username: 'mobile-admin',
      role: authState.role,
    },
    isAuthenticated: true,
    logout: vi.fn(),
    authedFetch: vi.fn(),
  }),
}));

vi.mock('../api/messages', () => ({
  getMessageSummary: vi.fn(async () => ({ total_count: 0 })),
}));

beforeEach(() => {
  authState.role = 'admin';
});

it('shows every desktop admin destination in the compact mobile account menu', () => {
  render(<MemoryRouter><UserMenu compact messageCount={0} /></MemoryRouter>);

  fireEvent.click(screen.getByRole('button', { name: 'Open account menu' }));

  const destinations = [
    ['ACT moderation', '/act/moderation'],
    ['Forecast review', '/forecasts/moderation'],
    ['System event ledger', '/admin/system-posts'],
    ['Community posts', '/admin/community-posts'],
    ['Agenda proposal review', '/admin/agenda-proposals'],
  ];
  for (const [name, href] of destinations) {
    expect(screen.getByRole('link', { name }).getAttribute('href')).toBe(href);
  }
});

it('does not expose admin destinations to non-admin members', () => {
  authState.role = 'free';
  render(<MemoryRouter><UserMenu compact messageCount={0} /></MemoryRouter>);

  fireEvent.click(screen.getByRole('button', { name: 'Open account menu' }));

  expect(screen.queryByRole('link', { name: 'Agenda proposal review' })).toBeNull();
  expect(screen.queryByRole('link', { name: 'ACT moderation' })).toBeNull();
  expect(screen.queryByRole('link', { name: 'Community posts' })).toBeNull();
});
