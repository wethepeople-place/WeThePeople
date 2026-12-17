import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import AccountPage from '../pages/AccountPage';

const { authedFetch } = vi.hoisted(() => ({
  authedFetch: vi.fn(),
}));

vi.mock('../contexts/AuthContext', () => ({
  useAuth: () => ({
    user: {
      id: 42,
      email: 'ilya@example.test',
      display_name: 'Ilya Ripa',
      username: 'ilusha42',
      role: 'admin',
      created_at: '2026-01-01T00:00:00Z',
    },
    isAuthenticated: true,
    loading: false,
    logout: vi.fn(),
    refresh: vi.fn(),
    authedFetch,
  }),
}));

function response(payload: unknown, status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => payload,
  } as Response;
}

beforeEach(() => {
  authedFetch.mockReset();
  authedFetch.mockImplementation(async (input: RequestInfo, init?: RequestInit) => {
    const url = String(input);
    if (url.includes('/auth/api-keys') && init?.method === 'POST') {
      const body = JSON.parse(String(init.body));
      return response(
        {
          id: 6,
          name: body.name,
          scopes: body.scopes,
          raw_key: 'wtp_test_raw_key',
          created_at: '2026-12-17T00:00:00Z',
          expires_at: body.expires_in_days
            ? '2026-12-18T00:00:00Z'
            : null,
        },
        201,
      );
    }
    if (url.includes('/auth/api-keys')) return response([]);
    if (url.includes('/auth/watchlist')) return response({ items: [] });
    if (url.includes('/auth/personalization')) {
      return response({
        zip_code: '21136',
        home_state: 'MD',
        lifestyle_categories: [],
        current_concern: null,
      });
    }
    return response({
      zip_code: '21136',
      digest_opt_in: true,
      alert_opt_in: true,
    });
  });
});

function renderApiKeys() {
  render(
    <MemoryRouter initialEntries={['/account?tab=apikeys']}>
      <AccountPage />
    </MemoryRouter>,
  );
}

describe('account API key creation', () => {
  it('creates a one-day creator-video key with only the required scopes', async () => {
    renderApiKeys();

    fireEvent.click(await screen.findByRole('button', { name: '+ New key' }));
    fireEvent.change(screen.getByLabelText('Key name'), {
      target: { value: 'postiz-acceptance-20261217' },
    });
    fireEvent.change(screen.getByLabelText('Access'), {
      target: { value: 'creator-video' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Create key' }));

    await screen.findByText('wtp_test_raw_key');
    const createCall = authedFetch.mock.calls.find(
      ([input, init]) =>
        String(input).includes('/auth/api-keys') && init?.method === 'POST',
    );
    expect(createCall).toBeTruthy();
    expect(JSON.parse(String(createCall?.[1]?.body))).toEqual({
      name: 'postiz-acceptance-20261217',
      scopes: ['creator:upload', 'creator:publish'],
      expires_in_days: 1,
    });
  });

  it('preserves non-expiring read-only keys as the default', async () => {
    renderApiKeys();

    fireEvent.click(await screen.findByRole('button', { name: '+ New key' }));
    fireEvent.click(screen.getByRole('button', { name: 'Create key' }));

    await waitFor(() => {
      expect(
        authedFetch.mock.calls.some(
          ([input, init]) =>
            String(input).includes('/auth/api-keys') && init?.method === 'POST',
        ),
      ).toBe(true);
    });
    const createCall = authedFetch.mock.calls.find(
      ([input, init]) =>
        String(input).includes('/auth/api-keys') && init?.method === 'POST',
    );
    expect(JSON.parse(String(createCall?.[1]?.body))).toEqual({
      name: 'Production',
      scopes: ['read'],
    });
  });
});
