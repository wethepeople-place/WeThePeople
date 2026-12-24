import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom';

import WatchVideoPage from '../pages/WatchVideoPage';

vi.mock('../contexts/AuthContext', () => ({
  useAuth: () => ({ isAuthenticated: true, authedFetch: fetch }),
}));

vi.mock('../components/PostComposerModal', () => ({
  default: ({ open, onPublished }: { open: boolean; onPublished?: (postId: number, kind: 'post' | 'video') => void }) => open
    ? <button type="button" onClick={() => onPublished?.(99, 'video')}>Publish test link</button>
    : null,
}));

function RouteProbe() {
  const location = useLocation();
  return <output data-testid="route-probe">{location.pathname}{location.search}</output>;
}

const createdPost = {
  id: 99,
  body: 'This link was just published.',
  author: { id: 12, display_name: 'Link Publisher' },
  moderation_status: 'published',
  reply_count: 0,
  reply_total: 0,
  reply_limit: 3,
  reply_offset: 0,
  replies: [],
  created_at: '2026-12-15T12:00:00Z',
  updated_at: '2026-12-15T12:00:00Z',
  attachments: [{ type: 'issue', reference_id: 'uncategorized', label: 'Uncategorized' }],
  video_link: {
    provider: 'youtube',
    provider_video_id: 'new-link-99',
    canonical_url: 'https://www.youtube.com/watch?v=new-link-99',
  },
  native_video: null,
  image: null,
  reactions: { like: 0, insightful: 0, disagree: 0 },
  viewer_reactions: [],
  viewer_bookmarked: false,
  viewer_is_author: true,
};

describe('WatchVideoPage publishing refresh', () => {
  beforeEach(() => {
    Object.defineProperty(window, 'matchMedia', { configurable: true, value: vi.fn().mockReturnValue({ matches: false, addEventListener: vi.fn(), removeEventListener: vi.fn() }) });
    Object.defineProperty(HTMLElement.prototype, 'scrollIntoView', { configurable: true, value: vi.fn() });
    vi.stubGlobal('IntersectionObserver', class { observe() {} unobserve() {} disconnect() {} });
  });

  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it.each(['/?post=100', '/watch/community-100'])(
    'opens the exact post from %s when the feed page and video projection omit it',
    async (path) => {
      const exactPost = { ...createdPost, id: 100, body: 'Found the exact published post.' };
      const otherPost = { ...createdPost, id: 101, body: 'Another newer feed post.', created_at: '2026-12-24T12:00:00Z' };
      vi.stubGlobal('fetch', vi.fn(async (input: string) => {
        const url = String(input);
        if (url.includes('/discussions/100')) return { ok: true, json: async () => exactPost };
        if (url.includes('/videos/community-100')) return { ok: false, status: 404 };
        if (url.includes('/discussions')) return { ok: true, json: async () => ({ total: 1, items: [otherPost] }) };
        if (url.includes('/feed/preferences')) return { ok: true, json: async () => ({ hidden_types: [], community_scope: 'all' }) };
        if (url.includes('/feed/government') || url.includes('/issues')) return { ok: true, json: async () => ({ items: [] }) };
        return { ok: true, json: async () => ({ videos: [], next_cursor: null, has_more: false }) };
      }));

      render(<MemoryRouter initialEntries={[path]}><Routes>
        <Route path="/" element={<WatchVideoPage />} />
        <Route path="/watch/:videoId" element={<WatchVideoPage />} />
      </Routes></MemoryRouter>);

      await screen.findByText(exactPost.body);
      expect(document.querySelector('[data-feed-post-id]')?.getAttribute('data-feed-post-id')).toBe('100');
      expect(screen.getByText(otherPost.body)).toBeTruthy();
    },
  );

  it('shows a newly published link immediately when its video projection is not ready', async () => {
    const fetchMock = vi.fn().mockImplementation((input: string) => {
      const url = String(input);
      if (url.includes('/discussions/99')) return Promise.resolve({ ok: true, json: async () => createdPost });
      if (url.includes('/videos/community-99')) return Promise.resolve({ ok: false, status: 404 });
      if (url.includes('/discussions')) return Promise.resolve({ ok: true, json: async () => ({ total: 0, limit: 4, offset: 0, items: [] }) });
      if (url.includes('/feed/preferences')) return Promise.resolve({ ok: true, json: async () => ({ hidden_types: [], community_scope: 'all' }) });
      if (url.includes('/issues')) return Promise.resolve({ ok: true, json: async () => ({ items: [] }) });
      if (url.includes('/feed/government')) return Promise.resolve({ ok: true, json: async () => ({ items: [], next_offset: null, has_more: false }) });
      if (url.includes('/politics/bills')) return Promise.resolve({ ok: true, json: async () => ({ total: 0, bills: [] }) });
      return Promise.resolve({ ok: true, json: async () => ({ videos: [], next_cursor: null, has_more: false }) });
    });
    vi.stubGlobal('fetch', fetchMock);

    render(<MemoryRouter initialEntries={['/']}><Routes>
      <Route path="/" element={<><WatchVideoPage /><RouteProbe /></>} />
    </Routes></MemoryRouter>);

    fireEvent.click(await screen.findByRole('button', { name: 'Share something with the community.' }));
    fireEvent.click(await screen.findByRole('button', { name: 'Publish test link' }));

    expect(await screen.findByText(createdPost.body)).toBeTruthy();
    await waitFor(() => expect(screen.getByTestId('route-probe').textContent).toBe('/?post=99'));
    expect(fetchMock.mock.calls.some(([input]) => String(input).includes('/discussions/99'))).toBe(true);
  });
});

