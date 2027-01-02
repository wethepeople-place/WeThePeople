import { cleanup, render, screen } from '@testing-library/react';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom';
import { afterEach, expect, it, vi } from 'vitest';
import LegacyDiscussionRedirect from '../components/LegacyDiscussionRedirect';
import SearchPage from '../pages/SearchPage';

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

it('links indexed discussions to feed posts on PoliticsGram', async () => {
  vi.stubEnv('VITE_SITE_IDENTITY', 'politicsgram');
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
    ok: true,
    json: async () => ({ query: 'food quality', results: [
      { entity_type: 'discussion', entity_id: '1128', url: '/discuss/1128', title: 'Facebook video about Food Quality' },
      { entity_type: 'issue', entity_id: 'food-quality', url: '/issues/food-quality', title: 'Food Quality' },
    ] }),
  }));
  render(<MemoryRouter initialEntries={['/search?q=food%20quality']}><SearchPage /></MemoryRouter>);
  expect((await screen.findByRole('link', { name: /Facebook video/ })).getAttribute('href')).toBe('/?post=1128');
  expect(screen.getByRole('link', { name: /^Food Quality/ }).getAttribute('href')).toBe('/issues/food-quality');
  expect(screen.getByRole('heading', { name: 'Search PoliticsGram' })).toBeTruthy();
  expect(screen.getByRole('button', { name: 'Posts' })).toBeTruthy();
  expect(screen.getByText('Post')).toBeTruthy();
  expect(screen.queryByText(/discussion/i)).toBeNull();
});

function Destination() {
  const { pathname, search } = useLocation();
  return <output>{pathname}{search}</output>;
}

it.each([
  ['/discuss/1128', '/?post=1128'],
  ['/discuss/1128/reply', '/?post=1128&comments=1'],
  ['/discuss?issue=food-quality', '/?issue=food-quality'],
  ['/discuss?video=community-1128', '/watch/community-1128?comments=1'],
  ['/discuss?compose=proposal', '/proposals?compose=proposal'],
])('redirects %s to %s', async (from, to) => {
  render(<MemoryRouter initialEntries={[from]}><Routes>
    <Route path="/discuss" element={<LegacyDiscussionRedirect />} />
    <Route path="/discuss/:postId" element={<LegacyDiscussionRedirect />} />
    <Route path="/discuss/:postId/reply" element={<LegacyDiscussionRedirect reply />} />
    <Route path="*" element={<Destination />} />
  </Routes></MemoryRouter>);
  expect((await screen.findByRole('status')).textContent).toBe(to);
});
