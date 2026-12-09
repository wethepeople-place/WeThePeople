import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { AuthProvider, useAuth } from './AuthContext';

function jsonResponse(status: number, body: unknown) {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  } as Response;
}

function AuthProbe() {
  const { authedFetch, isAuthenticated, loading, login, logout } = useAuth();
  return (
    <div>
      <span>{loading ? 'loading' : isAuthenticated ? 'signed-in' : 'signed-out'}</span>
      <button type="button" onClick={() => login('Member@Example.com', 'password')}>
        Log in
      </button>
      <button type="button" onClick={() => authedFetch('https://api.wethepeople.place/private')}>
        Load private data
      </button>
      <button type="button" onClick={() => logout()}>
        Log out
      </button>
    </div>
  );
}

describe('AuthProvider session restoration', () => {
  beforeEach(() => {
    localStorage.clear();
    vi.restoreAllMocks();
  });

  it('restores a cookie-backed session when localStorage has no access token', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      jsonResponse(200, {
        id: 42,
        email: 'member@example.com',
        role: 'free',
        display_name: 'Member',
        zip_code: '21136',
      }),
    );
    vi.stubGlobal('fetch', fetchMock);

    render(<AuthProvider><AuthProbe /></AuthProvider>);

    await waitFor(() => expect(screen.getByText('signed-in')).toBeTruthy());
    expect(localStorage.getItem('wtp_profile_zip')).toBe('21136');
    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringMatching(/\/auth\/me$/),
      expect.objectContaining({ credentials: 'include', headers: {} }),
    );
  });

  it('includes credentials when logging in and reloading the user', async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(jsonResponse(401, { detail: 'Not authenticated' }))
      .mockResolvedValueOnce(jsonResponse(200, {
        access_token: 'new-access-token',
        refresh_token: 'new-refresh-token',
      }))
      .mockResolvedValueOnce(jsonResponse(200, {
        id: 42,
        email: 'member@example.com',
        role: 'free',
        display_name: 'Member',
      }));
    vi.stubGlobal('fetch', fetchMock);

    render(<AuthProvider><AuthProbe /></AuthProvider>);
    await waitFor(() => expect(screen.getByText('signed-out')).toBeTruthy());

    localStorage.setItem('wtp_signed_out', '1');
    fireEvent.click(screen.getByRole('button', { name: 'Log in' }));
    await waitFor(() => expect(screen.getByText('signed-in')).toBeTruthy());

    expect(fetchMock.mock.calls[1]).toEqual([
      expect.stringMatching(/\/auth\/login$/),
      expect.objectContaining({ credentials: 'include' }),
    ]);
    expect(fetchMock.mock.calls[2]).toEqual([
      expect.stringMatching(/\/auth\/me$/),
      expect.objectContaining({ credentials: 'include' }),
    ]);
    expect(localStorage.getItem('wtp_signed_out')).toBeNull();
  });

  it('uses the session cookie for authenticated API calls by default', async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(jsonResponse(200, {
        id: 42,
        email: 'member@example.com',
        role: 'free',
      }))
      .mockResolvedValueOnce(jsonResponse(200, { ok: true }));
    vi.stubGlobal('fetch', fetchMock);

    render(<AuthProvider><AuthProbe /></AuthProvider>);
    await waitFor(() => expect(screen.getByText('signed-in')).toBeTruthy());

    fireEvent.click(screen.getByRole('button', { name: 'Load private data' }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2));
    expect(fetchMock.mock.calls[1]).toEqual([
      'https://api.wethepeople.place/private',
      expect.objectContaining({ credentials: 'include' }),
    ]);
  });

  it('clears the server cookie and suppresses cookie restoration on logout', async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(jsonResponse(200, {
        id: 42,
        email: 'member@example.com',
        role: 'free',
      }))
      .mockResolvedValueOnce(jsonResponse(204, null));
    vi.stubGlobal('fetch', fetchMock);

    render(<AuthProvider><AuthProbe /></AuthProvider>);
    await waitFor(() => expect(screen.getByText('signed-in')).toBeTruthy());

    fireEvent.click(screen.getByRole('button', { name: 'Log out' }));
    await waitFor(() => expect(screen.getByText('signed-out')).toBeTruthy());
    expect(localStorage.getItem('wtp_signed_out')).toBe('1');
    expect(fetchMock.mock.calls[1]).toEqual([
      expect.stringMatching(/\/auth\/logout$/),
      expect.objectContaining({ method: 'POST', credentials: 'include' }),
    ]);
  });
});

