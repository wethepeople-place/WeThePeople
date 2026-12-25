import { fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { beforeEach, expect, it, vi } from 'vitest';

import CommunityPostsAdminPage from '../pages/CommunityPostsAdminPage';

const auth = vi.hoisted(() => ({ role: 'admin', authedFetch: vi.fn() }));
vi.mock('../contexts/AuthContext', () => ({
  useAuth: () => ({ user: { role: auth.role }, loading: false, authedFetch: auth.authedFetch }),
}));

const post = {
  post_id: 17, upload_id: null, author_id: 2, author_label: 'Jane', body: 'A civic post',
  kind: 'text', status: 'published', issue_label: 'Housing', source_url: null,
  has_image: false, created_at: '2026-12-01T18:00:00Z',
};

beforeEach(() => {
  auth.role = 'admin';
  auth.authedFetch.mockReset();
});

function renderAdminRoute() {
  return render(<MemoryRouter initialEntries={['/admin/community-posts']}>
    <Routes>
      <Route path="/admin/community-posts" element={<CommunityPostsAdminPage />} />
      <Route path="/" element={<p>Public home</p>} />
    </Routes>
  </MemoryRouter>);
}

it('lists member submissions and filters on the server', async () => {
  auth.authedFetch
    .mockResolvedValueOnce({ ok: true, json: async () => ({ total: 1, items: [post] }) })
    .mockResolvedValueOnce({ ok: true, json: async () => ({ total: 1, items: [{ ...post, status: 'hidden' }] }) });
  renderAdminRoute();

  expect(await screen.findByText('A civic post')).toBeTruthy();
  expect(screen.getByRole('link', { name: 'View in public feed' }).getAttribute('href')).toBe('/?post=17');
  fireEvent.change(screen.getByLabelText('Status'), { target: { value: 'hidden' } });
  expect(await screen.findByText('Hidden', { selector: 'span' })).toBeTruthy();
  expect(auth.authedFetch.mock.calls[1][0]).toContain('limit=30&offset=0&status=hidden');
  expect(screen.queryByRole('link', { name: 'View in public feed' })).toBeNull();
});

it('redirects ordinary members before requesting private submissions', async () => {
  auth.role = 'free';
  renderAdminRoute();
  expect(await screen.findByText('Public home')).toBeTruthy();
  expect(auth.authedFetch).not.toHaveBeenCalled();
});
