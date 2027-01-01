import { fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { expect, it, vi } from 'vitest';

import AccountPage from '../pages/AccountPage';

const { authedFetch } = vi.hoisted(() => ({
  authedFetch: vi.fn(),
}));
const testUser = {
  id: 42, email: 'member@example.test', display_name: 'Original Name',
  username: 'original', role: 'free', created_at: '2026-01-01T00:00:00Z',
};
const refresh = vi.fn();
vi.mock('../contexts/AuthContext', () => ({
  useAuth: () => ({
    user: testUser, isAuthenticated: true, loading: false, logout: vi.fn(), refresh, authedFetch,
  }),
}));

it('blocks taken handles and saves both names without overwriting the existing ZIP', async () => {
  authedFetch.mockImplementation(async (url: string) => {
    const data = url.includes('username-availability')
      ? { available: url.endsWith('new_handle'), reason: 'Username is already taken' }
      : { zip_code: '01234', items: [], lifestyle_categories: [] };
    return { ok: true, json: async () => data };
  });
  render(<MemoryRouter initialEntries={['/account?tab=profile']}><AccountPage /></MemoryRouter>);
  await screen.findByDisplayValue('01234');
  const name = screen.getByLabelText('Display name');
  const username = screen.getByLabelText('Username');
  const save = screen.getByRole('button', { name: 'Save changes' });
  fireEvent.change(name, { target: { value: ' New Name ' } });
  fireEvent.change(username, { target: { value: 'taken' } });
  await screen.findByText('Username is already taken');
  expect(save.hasAttribute('disabled')).toBe(true);
  fireEvent.change(username, { target: { value: '@New_Handle' } });
  await screen.findByText('Username is available.');
  fireEvent.click(save);
  await screen.findByText('Saved.');
  expect(authedFetch).toHaveBeenCalledWith(expect.stringMatching(/\/auth\/profile$/), expect.objectContaining({
    method: 'POST',
    body: JSON.stringify({ username: 'new_handle', display_name: 'New Name' }),
  }));
  expect(refresh).toHaveBeenCalled();
});
