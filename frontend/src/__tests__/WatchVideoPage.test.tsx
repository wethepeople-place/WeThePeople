import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom';

import EcosystemNav from '../components/EcosystemNav';
import WatchVideoPage, { publishedFeedPath, reconcilePublishedFeedItem } from '../pages/WatchVideoPage';

let mockAuthenticated = false;
let mockUser: { id: number } | null = null;
vi.mock('../contexts/AuthContext', () => ({ useAuth: () => ({ isAuthenticated: mockAuthenticated, user: mockUser, authedFetch: fetch }) }));

const makeVideo = (overrides: Record<string, unknown> = {}) => ({
  video_id: 'community-42', content_origin: 'community', creator_label: 'PBS NewsHour', creator_user_id: 3, viewer_is_author: false,
  caption: 'A civic video about housing policy', transcript: null,
  media_url: 'https://www.youtube.com/watch?v=maODCSHgPww', published_at: '2026-11-10T00:00:00Z',
  delivery: { mode: 'official_embed', provider: 'youtube', provider_video_id: 'maODCSHgPww', canonical_url: 'https://www.youtube.com/watch?v=maODCSHgPww', source_label: 'PBS NewsHour', poster_url: '/videos/community/42/poster', development_only: false },
  accessibility: null, source: { url: 'https://www.youtube.com/watch?v=maODCSHgPww', publisher: 'PBS NewsHour' },
  issue: { slug: 'housing-rent', title: 'Housing & Rent' }, bills: [{ bill_id: 'hr2041', title: 'Housing bill' }], discussion_post_id: 42,
  like_count: 8, dislike_count: 2, discussion_count: 1, liked: false, disliked: false, saved: false,
  summary_points: ['Federal debt is the total amount the government owes.', 'Annual deficits add to the national debt.', 'Interest costs take up part of the federal budget.', 'Debt choices affect future budgets.'],
  summary_status: 'ready', ...overrides,
});

const post = {
  id: 7, body: 'Three bipartisan housing bills just cleared committee this week.',
  author: { id: 2, display_name: 'Elena Morales' }, moderation_status: 'published' as const,
  reply_count: 3, created_at: '2026-11-28T00:00:00Z', updated_at: '2026-11-28T00:00:00Z',
  attachments: [{ type: 'issue' as const, reference_id: 'housing-rent', label: 'Housing & Rent' }],
  image: null, reactions: { like: 14, insightful: 0, disagree: 0 }, viewer_reactions: [], viewer_bookmarked: false,
};

function mockVisibleVideoFrame() {
  const original = HTMLElement.prototype.getBoundingClientRect;
  vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockImplementation(function (this: HTMLElement) {
    if (this.dataset.videoId || this.hasAttribute('data-feed-autoplay-media')) {
      return new DOMRect(0, 120, 700, 240);
    }
    return original.call(this);
  });
}

function RouteProbe() {
  const location = useLocation();
  return <output data-testid="route-probe">{location.pathname}{location.search}</output>;
}

describe('WatchVideoPage civic feed redesign', () => {
  it('uses the canonical video route after a video-link post is published', () => {
    expect(publishedFeedPath(687, 'video')).toBe('/watch/community-687');
    expect(publishedFeedPath(683, 'post')).toBe('/?post=683');
  });

  it('reconciles only the newly published video card without reloading the feed', async () => {
    const loadPost = vi.fn().mockResolvedValue({ id: 687, body: 'Updated after moderation' });
    const loadVideo = vi.fn().mockResolvedValue({ video_id: 'community-687', summary_status: 'ready' });
    const onPost = vi.fn();
    const onVideo = vi.fn();

    await reconcilePublishedFeedItem({ kind: 'video', loadPost, loadVideo, onPost, onVideo });

    expect(loadPost).toHaveBeenCalledOnce();
    expect(loadVideo).toHaveBeenCalledOnce();
    expect(onPost).toHaveBeenCalledWith({ id: 687, body: 'Updated after moderation' });
    expect(onVideo).toHaveBeenCalledWith({ video_id: 'community-687', summary_status: 'ready' });
  });

  it('shows a branded spinner while the feed loads', () => {
    vi.stubGlobal('fetch', vi.fn(() => new Promise(() => undefined)));

    const { container } = render(<MemoryRouter initialEntries={['/videos']}><Routes><Route path="/videos" element={<WatchVideoPage />} /></Routes></MemoryRouter>);

    expect(screen.getByRole('status', { name: 'Loading feed' })).toBeTruthy();
    expect(screen.getByText('Loading')).toBeTruthy();
    expect(container.querySelector('.animate-spin')).toBeTruthy();
  });

  it('repairs an old video route when the shared link is actually a social post', async () => {
    vi.stubGlobal('fetch', vi.fn().mockImplementation((input: string) => {
      const url = String(input);
      if (url.endsWith('/videos/community-778')) return Promise.resolve({ ok: false, status: 404 });
      if (url.endsWith('/discussions/778')) return Promise.resolve({ ok: true, json: async () => ({ ...post, id: 778, video_link: { provider: 'tiktok', provider_video_id: '7717984928373165333', canonical_url: 'https://www.tiktok.com/@al_pachinohimselff/photo/7717984928373165333' } }) });
      if (url.includes('/discussions')) return Promise.resolve({ ok: true, json: async () => ({ items: [] }) });
      if (url.includes('/issues')) return Promise.resolve({ ok: true, json: async () => ({ items: [] }) });
      if (url.includes('/politics/bills')) return Promise.resolve({ ok: true, json: async () => ({ total: 0, bills: [] }) });
      if (url.includes('/feed/government')) return Promise.resolve({ ok: true, json: async () => ({ items: [] }) });
      return Promise.resolve({ ok: true, json: async () => ({ videos: [], next_cursor: null, has_more: false }) });
    }));

    render(<MemoryRouter initialEntries={['/watch/community-778']}><Routes>
      <Route path="/watch/:videoId" element={<><WatchVideoPage /><RouteProbe /></>} />
      <Route path="/" element={<RouteProbe />} />
    </Routes></MemoryRouter>);

    await waitFor(() => expect(screen.getByTestId('route-probe').textContent).toBe('/?post=778'));
  });

  beforeEach(() => {
    mockAuthenticated = false;
    mockUser = null;
    window.localStorage.clear();
    window.sessionStorage.clear();
    Object.defineProperty(window, 'matchMedia', { configurable: true, value: vi.fn().mockReturnValue({ matches: false, addEventListener: vi.fn(), removeEventListener: vi.fn() }) });
    Object.defineProperty(HTMLElement.prototype, 'scrollIntoView', { configurable: true, value: vi.fn() });
    vi.spyOn(window, 'scrollTo').mockImplementation(() => undefined);
    vi.stubGlobal('IntersectionObserver', class { observe() {} unobserve() {} disconnect() {} });
  });
  afterEach(() => { vi.useRealTimers(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

  it('opens a shared system permalink as one focused official update', async () => {
    let observeHeadline: (() => void) | undefined;
    vi.stubGlobal('IntersectionObserver', class {
      constructor(private callback: (entries: Partial<IntersectionObserverEntry>[]) => void) {}
      observe(target: Element) {
        if (target.tagName === 'H2' && target.closest('[data-official-event-id]')) {
          observeHeadline = () => this.callback([{ target, isIntersecting: true, intersectionRatio: 1 }]);
        }
      }
      disconnect() {}
    });
    const eventId = `enforcement:${'a'.repeat(64)}`;
    const officialEvent = {
      id: eventId,
      event_type: 'enforcement_action',
      label: 'Official enforcement action',
      headline: 'General Atomics enters a public consent decree',
      summary: 'The official source reports a proposed consent decree.',
      occurred_at: '2026-12-20T00:00:00Z',
      published_at: '2026-12-22T00:00:00Z',
      importance: 80,
      bill_id: null,
      bill_display: null,
      bill_title: null,
      bill_summary: null,
      person: null,
      issue: { slug: 'wars', title: 'Wars' },
      influence_entity_name: 'General Atomics',
      influence_path: '/defense/general-atomics',
      influence_agency: 'DOJ',
      source_label: 'Department of Justice',
      source_url: 'https://www.justice.gov/example-record',
      like_count: 0,
      dislike_count: 0,
      comment_count: 0,
      liked: false,
      disliked: false,
      saved: false,
    };
    const requests: string[] = [];
    vi.stubGlobal('fetch', vi.fn().mockImplementation((input: string) => {
      const url = String(input);
      requests.push(url);
      if (url.includes(`/feed/government/${encodeURIComponent(eventId)}`)) return Promise.resolve({ ok: true, json: async () => officialEvent });
      if (url.includes('/issues')) return Promise.resolve({ ok: true, json: async () => ({ items: [] }) });
      if (url.includes('/politics/bills')) return Promise.resolve({ ok: true, json: async () => ({ total: 0, bills: [] }) });
      return Promise.resolve({ ok: true, json: async () => ({ items: [], videos: [], next_cursor: null, has_more: false }) });
    }));

    render(<MemoryRouter initialEntries={[`/?system=${encodeURIComponent(eventId)}`]}><Routes><Route path="/" element={<WatchVideoPage />} /></Routes></MemoryRouter>);

    expect(await screen.findByText(officialEvent.headline)).toBeTruthy();
    expect(screen.getByRole('region', { name: 'Selected official update' })).toBeTruthy();
    expect(screen.getByRole('link', { name: 'Open the full feed' }).getAttribute('href')).toBe('/');
    expect(screen.queryByRole('button', { name: 'Tune my feed' })).toBeNull();
    expect(screen.queryByRole('button', { name: 'Share something with the community.' })).toBeNull();
    expect(requests.some((url) => url.includes(`/feed/government/${encodeURIComponent(eventId)}`))).toBe(true);
    expect(requests.some((url) => /\/videos\?/.test(url))).toBe(false);
    // Tall mobile cards must count as read when their headline is visible.
    expect(observeHeadline).toBeDefined();
    act(() => observeHeadline?.());
    await waitFor(() => expect(JSON.parse(window.localStorage.getItem('wtp-feed-seen-v1:guest') || '[]')).toContain(`government:${eventId}`), { timeout: 2000 });
  });

  it('renders text and video in one natural-height 740px feed', async () => {
    vi.stubGlobal('fetch', vi.fn().mockImplementation((input: string) => {
      const url = String(input);
      if (url.includes('/discussions')) return Promise.resolve({ ok: true, json: async () => ({ items: [post] }) });
      if (url.includes('/issues')) return Promise.resolve({ ok: true, json: async () => ({ items: [] }) });
      if (url.includes('/politics/bills')) return Promise.resolve({ ok: true, json: async () => ({ total: 0, bills: [] }) });
      return Promise.resolve({ ok: true, json: async () => ({ videos: [makeVideo()], next_cursor: null, has_more: false }) });
    }));

    const { container } = render(<MemoryRouter initialEntries={['/videos']}><Routes><Route path="/videos" element={<WatchVideoPage />} /><Route path="/videos/:videoId" element={<WatchVideoPage />} /></Routes></MemoryRouter>);
    const feed = await screen.findByRole('main', { name: 'Civic feed' });
    expect(feed.className).not.toContain('snap-');
    expect(feed.className).not.toContain('overflow-y-auto');
    const feedColumn = Array.from(container.querySelectorAll('div')).find((node) => node.className.includes('max-w-[740px]'));
    expect(feedColumn).toBeTruthy();
    expect(feedColumn?.className).toContain('mx-auto');
    expect(feedColumn?.className).not.toContain('xl:mx-0');
    expect(screen.queryByRole('complementary', { name: 'Politics navigation' })).toBeNull();
    expect(screen.getByText(post.body)).toBeTruthy();
    expect(screen.getByText('A civic video about housing policy')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Share something with the community.' })).toBeTruthy();
    const composer = screen.getByRole('button', { name: /Share something with the community/ });
    const quickComposer = composer.closest('aside');
    expect(quickComposer?.className).toContain('border');
    expect(quickComposer?.className).toContain('max-w-full');
    expect(quickComposer?.className).toContain('overflow-hidden');
    expect(feed.className).toContain('overflow-x-clip');
    expect(feedColumn?.className).toContain('overflow-x-clip');
    const constrainedVideoCard = container.querySelector<HTMLElement>('[data-video-id]');
    expect(constrainedVideoCard?.className).toContain('w-full');
    expect(constrainedVideoCard?.className).toContain('min-w-0');
    expect(constrainedVideoCard?.className).toContain('max-w-full');
    const constrainedCommunityCard = container.querySelector<HTMLElement>('[data-feed-post-id]');
    expect(constrainedCommunityCard?.className).toContain('w-full');
    expect(constrainedCommunityCard?.className).toContain('min-w-0');
    expect(constrainedCommunityCard?.className).toContain('max-w-full');
    expect(feed.className).toContain('pt-0');
    const tuneButton = screen.getByRole('button', { name: 'Tune my feed' });
    const tuneControl = tuneButton.closest('[data-feed-tune-control]');
    expect(tuneControl?.className).toContain('justify-center');
    expect(tuneControl?.className).toContain('pt-5');
    expect(tuneButton.className).toContain('min-h-11');
    expect(composer.closest('.sticky')).toBeNull();
    expect(quickComposer?.parentElement?.className).toContain('pt-0');
    expect(screen.getByRole('heading', { name: 'Civic feed', level: 1 }).className).toContain('sr-only');
    expect(screen.getAllByRole('button', { name: 'Choose feed topic from Housing & Rent' })).toHaveLength(2);
    const agendaLinks = screen.getAllByRole('link', { name: 'View Housing & Rent agenda' });
    expect(agendaLinks).toHaveLength(2);
    for (const link of agendaLinks) {
      expect(link.getAttribute('href')).toBe('/issues/housing-rent');
      expect(link.textContent).toContain('Agenda');
      expect(link.textContent).toContain('Housing & Rent');
      expect(link.className).toContain('min-h-12');
      expect(link.className).toContain('sm:min-h-16');
      expect(link.className).toContain('border-white/10');
      expect(link.className).toContain('bg-white/[0.03]');
      expect(link.className).toContain('text-slate-200');
      expect(link.className).not.toContain('bg-[#F5B800]');
      expect(link.parentElement?.className).toContain('grid-cols-3');
    }
    const jobsLinks = screen.getAllByRole('link', { name: 'View Housing & Rent jobs' });
    expect(jobsLinks).toHaveLength(2);
    for (const link of jobsLinks) {
      expect(link.getAttribute('href')).toBe('/issues/housing-rent#federal-jobs');
      expect(link.textContent).toContain('Jobs');
      expect(link.textContent).toContain('Housing & Rent');
      expect(link.className).toContain('min-h-12');
      expect(link.className).toContain('sm:min-h-16');
      expect(link.className).toContain('border-white/10');
      expect(link.className).toContain('bg-white/[0.03]');
      expect(link.className).toContain('text-slate-200');
      expect(link.className).not.toContain('border-[#38BDF8]/55');
    }
    const actLinks = screen.getAllByRole('link', { name: 'Act on Housing & Rent' });
    expect(actLinks).toHaveLength(1);
    for (const link of actLinks) {
      expect(link.getAttribute('href')).toBe('/act?topic=housing-rent&q=Housing+%26+Rent#act-option-petitions');
      expect(link.textContent).toContain('ACT');
      expect(link.textContent).toContain('Housing & Rent');
      expect(link.className).toContain('min-h-12');
      expect(link.className).toContain('sm:min-h-16');
      expect(link.className).toContain('border-[#F5B800]/45');
      expect(link.className).toContain('bg-[#F5B800]/[0.04]');
      expect(link.className).toContain('text-[#F8C21A]');
      expect(link.className).not.toContain('border-[#22C55E]/55');
      expect(link.className).not.toContain('text-[#86EFAC]');
    }
    expect(screen.queryByText('View Agenda')).toBeNull();
    const videoCard = container.querySelector('[data-video-id="community-42"]');
    const videoCommentsButton = videoCard?.querySelector('button[aria-label="Comments, 1"]');
    const videoCommentPreview = videoCard?.querySelector('[aria-label="WeThePeople comment previews"]');
    expect(videoCommentsButton).toBeTruthy();
    expect(videoCommentPreview).toBeTruthy();
    expect(Boolean(videoCommentsButton && videoCommentPreview && (videoCommentsButton.compareDocumentPosition(videoCommentPreview) & Node.DOCUMENT_POSITION_FOLLOWING))).toBe(true);
  });

  it('removes a deleted post locally and repairs retained horizontal feed scroll', async () => {
    mockAuthenticated = true;
    mockUser = { id: 2 };
    const ownedPost = { ...post, viewer_is_author: true };
    const remainingPost = { ...post, id: 8, body: 'This post stays in the feed.' };
    const fetchMock = vi.fn().mockImplementation((input: string | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.includes('/discussions/7') && init?.method === 'DELETE') {
        return Promise.resolve({ ok: true, status: 204 });
      }
      if (url.includes('/discussions')) return Promise.resolve({ ok: true, json: async () => ({ items: [ownedPost, remainingPost], has_more: false }) });
      if (url.includes('/issues')) return Promise.resolve({ ok: true, json: async () => ({ items: [] }) });
      if (url.includes('/politics/bills')) return Promise.resolve({ ok: true, json: async () => ({ total: 0, bills: [] }) });
      if (url.includes('/feed/government')) return Promise.resolve({ ok: true, json: async () => ({ items: [] }) });
      return Promise.resolve({ ok: true, json: async () => ({ videos: [], next_cursor: null, has_more: false }) });
    });
    vi.stubGlobal('fetch', fetchMock);
    vi.spyOn(window, 'requestAnimationFrame').mockImplementation((callback) => { callback(0); return 1; });

    const { container } = render(<MemoryRouter initialEntries={['/videos']}><Routes><Route path="/videos" element={<WatchVideoPage />} /></Routes></MemoryRouter>);
    expect(await screen.findByText(post.body)).toBeTruthy();
    const feedRoot = container.querySelector<HTMLElement>('[data-feed-scroll-root]');
    const feedScrollTo = vi.fn(() => { feedRoot!.scrollLeft = 0; });
    Object.defineProperty(feedRoot!, 'scrollTo', { configurable: true, value: feedScrollTo });
    document.documentElement.scrollLeft = 48;
    document.body.scrollLeft = 48;
    feedRoot!.scrollLeft = 48;
    const discussionLoadsBeforeDelete = fetchMock.mock.calls.filter(([input, init]) => String(input).includes('/discussions') && (!init || init.method !== 'DELETE')).length;

    const ownedCard = screen.getByText(post.body).closest('article')!;
    fireEvent.click(within(ownedCard).getByRole('button', { name: 'Post options' }));
    fireEvent.click(screen.getByRole('button', { name: 'Delete post' }));
    fireEvent.click(screen.getByRole('button', { name: 'Delete post' }));

    await waitFor(() => expect(screen.queryByText(post.body)).toBeNull());
    expect(screen.getByText(remainingPost.body)).toBeTruthy();
    expect(document.documentElement.scrollLeft).toBe(0);
    expect(document.body.scrollLeft).toBe(0);
    expect(feedRoot!.scrollLeft).toBe(0);
    expect(feedScrollTo).toHaveBeenCalledWith({ left: 0, behavior: 'auto' });
    expect(fetchMock.mock.calls.filter(([input, init]) => String(input).includes('/discussions') && (!init || init.method !== 'DELETE'))).toHaveLength(discussionLoadsBeforeDelete);
    expect(screen.queryByRole('status', { name: 'Loading feed' })).toBeNull();
  });

  it('clamps long video captions and expands them on request', async () => {
    const longCaption = 'The Department of Education announced a major agreement affecting millions of student loan borrowers. The plan changes when payments resume and explains how legal challenges affect borrowers across the country.';
    vi.spyOn(HTMLElement.prototype, 'scrollHeight', 'get').mockImplementation(function (this: HTMLElement) {
      return this.tagName === 'H2' ? 112 : 0;
    });
    vi.spyOn(HTMLElement.prototype, 'clientHeight', 'get').mockImplementation(function (this: HTMLElement) {
      return this.tagName === 'H2' && this.className.includes('line-clamp-') ? 56 : 112;
    });
    vi.stubGlobal('fetch', vi.fn().mockImplementation((input: string) => {
      const url = String(input);
      if (url.includes('/discussions')) return Promise.resolve({ ok: true, json: async () => ({ items: [] }) });
      if (url.includes('/issues')) return Promise.resolve({ ok: true, json: async () => ({ items: [] }) });
      if (url.includes('/politics/bills')) return Promise.resolve({ ok: true, json: async () => ({ total: 0, bills: [] }) });
      if (url.includes('/feed/government')) return Promise.resolve({ ok: true, json: async () => ({ items: [] }) });
      return Promise.resolve({ ok: true, json: async () => ({ videos: [makeVideo({ caption: longCaption })], next_cursor: null, has_more: false }) });
    }));

    render(<MemoryRouter initialEntries={['/videos']}><Routes><Route path="/videos" element={<WatchVideoPage />} /></Routes></MemoryRouter>);

    const heading = await screen.findByRole('heading', { name: longCaption });
    const more = screen.getByRole('button', { name: '\u2026 See more' });
    expect(heading.className).toContain('line-clamp-2');
    expect(heading.className).toContain('sm:line-clamp-3');
    expect(more.getAttribute('aria-expanded')).toBe('false');

    fireEvent.click(more);

    expect(heading.className).not.toContain('line-clamp-');
    expect(screen.getByRole('button', { name: 'See less' }).getAttribute('aria-expanded')).toBe('true');
  });

  it('shows profile, Follow, and Message actions beside every member-authored live-feed item', async () => {
    mockAuthenticated = true;
    mockUser = { id: 99 };
    vi.stubGlobal('fetch', vi.fn().mockImplementation((input: string) => {
      const url = String(input);
      if (url.includes('/discussions')) return Promise.resolve({ ok: true, json: async () => ({ items: [post] }) });
      if (url.includes('/issues')) return Promise.resolve({ ok: true, json: async () => ({ items: [] }) });
      if (url.includes('/politics/bills')) return Promise.resolve({ ok: true, json: async () => ({ total: 0, bills: [] }) });
      return Promise.resolve({ ok: true, json: async () => ({ videos: [makeVideo()], next_cursor: null, has_more: false }) });
    }));

    render(<MemoryRouter initialEntries={['/videos']}><Routes><Route path="/videos" element={<WatchVideoPage />} /></Routes></MemoryRouter>);

    expect((await screen.findByRole('link', { name: 'Message PBS NewsHour' })).getAttribute('href')).toBe('/messages?new=3&name=PBS+NewsHour');
    expect(screen.getByRole('button', { name: 'Follow PBS NewsHour' })).toBeTruthy();
    expect(screen.getByRole('link', { name: "View PBS NewsHour's profile" }).getAttribute('href')).toBe('/members/3');
    expect(screen.getByRole('link', { name: 'Message Elena Morales' }).getAttribute('href')).toBe('/messages?new=2&name=Elena+Morales');
    expect(screen.getByRole('button', { name: 'Follow Elena Morales' })).toBeTruthy();
    expect(screen.getByRole('link', { name: "View Elena Morales's profile" }).getAttribute('href')).toBe('/members/2');
  });

  it('opens a member-only feed from usernames and sends author filters to every community source', async () => {
    const requests: string[] = [];
    vi.stubGlobal('fetch', vi.fn().mockImplementation((input: string) => {
      const url = String(input);
      requests.push(url);
      if (url.includes('/discussions')) return Promise.resolve({ ok: true, json: async () => ({ total: 1, items: [{ ...post, author: { id: 3, display_name: 'ilusha42' } }] }) });
      if (url.includes('/issues')) return Promise.resolve({ ok: true, json: async () => ({ items: [] }) });
      if (url.includes('/politics/bills')) return Promise.resolve({ ok: true, json: async () => ({ total: 0, bills: [] }) });
      if (url.includes('/feed/government')) return Promise.resolve({ ok: true, json: async () => ({ items: [] }) });
      return Promise.resolve({ ok: true, json: async () => ({ videos: [makeVideo({ creator_label: 'ilusha42' })], next_cursor: null, has_more: false }) });
    }));

    render(<MemoryRouter initialEntries={['/?author=3&name=ilusha42']}><Routes><Route path="/" element={<WatchVideoPage />} /></Routes></MemoryRouter>);

    expect(await screen.findByRole('heading', { name: 'ilusha42' })).toBeTruthy();
    expect(screen.getByText("Only this member's posts are shown.")).toBeTruthy();
    expect(screen.getByRole('link', { name: 'Back to main feed' }).getAttribute('href')).toBe('/');
    expect(requests.some((url) => url.includes('/videos?') && url.includes('author_id=3'))).toBe(true);
    expect(requests.some((url) => url.includes('/discussions') && url.includes('author_id=3'))).toBe(true);
    expect(requests.some((url) => url.includes('/feed/government'))).toBe(false);
    expect(screen.getAllByRole('link', { name: 'ilusha42' }).some((link) => link.getAttribute('href')?.includes('author=3'))).toBe(true);
    expect(screen.queryByRole('button', { name: 'Share something with the community.' })).toBeNull();
    expect(screen.queryByRole('button', { name: /Tune my feed/i })).toBeNull();
  });

  it('shows a shared X post in the unified feed as a link card', async () => {
    const url = 'https://x.com/zerohedge/status/2131099243796410433';
    vi.stubGlobal('fetch', vi.fn().mockImplementation((input: string) => {
      const path = String(input);
      if (path.includes('/discussions')) return Promise.resolve({ ok: true, json: async () => ({ items: [{ ...post, body: url }] }) });
      if (path.includes('/issues')) return Promise.resolve({ ok: true, json: async () => ({ items: [] }) });
      if (path.includes('/politics/bills')) return Promise.resolve({ ok: true, json: async () => ({ total: 0, bills: [] }) });
      return Promise.resolve({ ok: true, json: async () => ({ videos: [], next_cursor: null, has_more: false }) });
    }));

    render(<MemoryRouter initialEntries={['/videos']}><Routes><Route path="/videos" element={<WatchVideoPage />} /></Routes></MemoryRouter>);
    const link = await screen.findByRole('link', { name: /Open the shared post on X/ });
    expect(link.getAttribute('href')).toBe(url);
    expect(screen.queryByText(url)).toBeNull();
  });

  it('opens the existing composer from the desktop header without reloading the feed', async () => {
    vi.stubGlobal('fetch', vi.fn().mockImplementation((input: string) => {
      const url = String(input);
      if (url.includes('/discussions')) return Promise.resolve({ ok: true, json: async () => ({ items: [] }) });
      if (url.includes('/issues')) return Promise.resolve({ ok: true, json: async () => ({ items: [] }) });
      if (url.includes('/politics/bills')) return Promise.resolve({ ok: true, json: async () => ({ total: 0, bills: [] }) });
      return Promise.resolve({ ok: true, json: async () => ({ videos: [makeVideo()], next_cursor: null, has_more: false }) });
    }));

    render(<MemoryRouter initialEntries={['/videos']}><Routes><Route path="/videos" element={<><EcosystemNav /><WatchVideoPage /></>} /></Routes></MemoryRouter>);
    expect(await screen.findByText('A civic video about housing policy')).toBeTruthy();

    fireEvent.click(screen.getByRole('link', { name: 'Create a civic post' }));

    expect(await screen.findByRole('dialog', { name: 'Create a civic post' })).toBeTruthy();
  });


  it('keeps background transcript processing invisible until bullets are cached', async () => {
    vi.stubGlobal('fetch', vi.fn().mockImplementation((input: string) => {
      const url = String(input);
      if (url.includes('/discussions')) return Promise.resolve({ ok: true, json: async () => ({ items: [] }) });
      if (url.includes('/issues')) return Promise.resolve({ ok: true, json: async () => ({ items: [] }) });
      if (url.includes('/politics/bills')) return Promise.resolve({ ok: true, json: async () => ({ total: 0, bills: [] }) });
      return Promise.resolve({ ok: true, json: async () => ({ videos: [makeVideo({ summary_points: [], summary_status: 'pending' })], next_cursor: null, has_more: false }) });
    }));

    render(<MemoryRouter initialEntries={['/videos/community-42']}><Routes><Route path="/videos/:videoId" element={<WatchVideoPage />} /></Routes></MemoryRouter>);
    expect(await screen.findByText('A civic video about housing policy')).toBeTruthy();
    expect(screen.queryByText('Creating video summary...')).toBeNull();
    expect(screen.queryByRole('heading', { name: 'Main points' })).toBeNull();
  });

  it('hides the entire main-points section when no summary is available', async () => {
    vi.stubGlobal('fetch', vi.fn().mockImplementation((input: string) => {
      const url = String(input);
      if (url.includes('/discussions')) return Promise.resolve({ ok: true, json: async () => ({ items: [] }) });
      if (url.includes('/issues')) return Promise.resolve({ ok: true, json: async () => ({ items: [] }) });
      if (url.includes('/politics/bills')) return Promise.resolve({ ok: true, json: async () => ({ total: 0, bills: [] }) });
      return Promise.resolve({ ok: true, json: async () => ({ videos: [makeVideo({ summary_points: [], summary_status: 'unavailable', viewer_is_author: true, delivery: { ...makeVideo().delivery, provider: 'tiktok' } })], next_cursor: null, has_more: false }) });
    }));

    render(<MemoryRouter initialEntries={['/videos/community-42']}><Routes><Route path="/videos/:videoId" element={<WatchVideoPage />} /></Routes></MemoryRouter>);
    expect(await screen.findByText('A civic video about housing policy')).toBeTruthy();
    expect(screen.queryByRole('heading', { name: 'Main points' })).toBeNull();
    expect(screen.queryByText(/couldn't retrieve a transcript/i)).toBeNull();
    expect(screen.queryByText('Upload video for summary')).toBeNull();
  });

  it('uses a topic dropdown, preserved video frame, civic action, and quiet social controls', async () => {
    mockVisibleVideoFrame();
    vi.stubGlobal('fetch', vi.fn().mockImplementation((input: string) => {
      const url = String(input);
      if (url.includes('/discussions')) return Promise.resolve({ ok: true, json: async () => ({ items: [] }) });
      if (url.includes('/issues')) return Promise.resolve({ ok: true, json: async () => ({ items: [] }) });
      if (url.includes('/politics/bills')) return Promise.resolve({ ok: true, json: async () => ({ total: 0, bills: [] }) });
      return Promise.resolve({ ok: true, json: async () => ({ videos: [makeVideo()], next_cursor: null, has_more: false }) });
    }));

    document.documentElement.scrollTop = 240;
    document.body.scrollTop = 240;
    const scrollSpy = HTMLElement.prototype.scrollIntoView as ReturnType<typeof vi.fn>;
    const { container } = render(<MemoryRouter initialEntries={['/videos/community-42']}><Routes><Route path="/videos/:videoId" element={<WatchVideoPage />} /></Routes></MemoryRouter>);
    await waitFor(() => expect(container.querySelectorAll('iframe')).toHaveLength(1));
    expect(document.documentElement.scrollTop).toBe(0);
    expect(document.body.scrollTop).toBe(0);
    expect(scrollSpy).not.toHaveBeenCalled();
    expect(screen.queryByRole('button', { name: 'Play video' })).toBeNull();
    expect(screen.getByRole('button', { name: 'Choose feed topic from Housing & Rent' })).toBeTruthy();
    const agendaLink = screen.getByRole('link', { name: 'View Housing & Rent agenda' });
    expect(agendaLink.getAttribute('href')).toBe('/issues/housing-rent');
    expect(agendaLink.textContent).toContain('Agenda');
    expect(agendaLink.textContent).toContain('Housing & Rent');
    expect(agendaLink.className).toContain('min-h-12');
    expect(agendaLink.className).toContain('sm:min-h-16');
    expect(agendaLink.className).toContain('border-white/10');
    expect(agendaLink.className).toContain('bg-white/[0.03]');
    expect(agendaLink.className).toContain('text-slate-200');
    const jobsLink = screen.getByRole('link', { name: 'View Housing & Rent jobs' });
    expect(jobsLink.getAttribute('href')).toBe('/issues/housing-rent#federal-jobs');
    expect(jobsLink.className).toContain('min-h-12');
    expect(jobsLink.className).toContain('border-white/10');
    expect(jobsLink.className).toContain('bg-white/[0.03]');
    const actLink = screen.getByRole('link', { name: 'Act on Housing & Rent' });
    expect(actLink.getAttribute('href')).toBe('/act?topic=housing-rent&q=Housing+%26+Rent#act-option-petitions');
    expect(actLink.className).toContain('min-h-12');
    expect(actLink.className).toContain('sm:min-h-16');
    expect(actLink.className).toContain('border-[#F5B800]/45');
    expect(actLink.className).toContain('bg-[#F5B800]/[0.04]');
    expect(actLink.className).toContain('text-[#F8C21A]');
    expect(actLink.className).toContain('hover:bg-[#F5B800]');
    expect(actLink.className.split(' ')).not.toContain('bg-[#F5B800]');
    expect(screen.getByText('PBS NewsHour - Original source')).toBeTruthy();
    expect(screen.getByRole('heading', { name: 'Main points' })).toBeTruthy();
    expect(screen.getByText('Federal debt is the total amount the government owes.')).toBeTruthy();
    expect(screen.queryByText('Debt choices affect future budgets.')).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'Show 1 more' }));
    expect(screen.getByText('Debt choices affect future budgets.')).toBeTruthy();
    expect(container.querySelector('[data-video-autoplay-id="community-42"]')?.className).toContain('aspect-video');
    expect(screen.getByRole('button', { name: /Like video, 8 likes/ }).textContent).toContain('Like');
    expect(screen.getByRole('button', { name: /Dislike video, 2 dislikes/ }).textContent).toContain('Dislike');
    expect(screen.getByRole('button', { name: 'Comments, 1' })).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Save video' })).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Share this video' })).toBeTruthy();
    expect(screen.queryByRole('img', { name: /sponsor/i })).toBeNull();
  });

  it('shows the full TikTok thumbnail in a portrait frame before playback', async () => {
    Object.defineProperty(window, 'matchMedia', { configurable: true, value: vi.fn().mockReturnValue({ matches: true, addEventListener: vi.fn(), removeEventListener: vi.fn() }) });
    const videoUrl = 'https://www.tiktok.com/@creator/video/7718245373420031263';
    const video = makeVideo({
      video_id: 'community-780',
      caption: 'TikTok video about Cost of Living',
      media_url: videoUrl,
      delivery: {
        ...makeVideo().delivery,
        provider: 'tiktok',
        provider_video_id: '7718245373420031263',
        canonical_url: videoUrl,
        source_label: 'TikTok',
        poster_url: '/videos/community/780/poster',
      },
      source: { url: videoUrl, publisher: 'TikTok' },
    });
    vi.stubGlobal('fetch', vi.fn().mockImplementation(async (input: string) => {
      if (String(input).includes('/videos')) {
        return { ok: true, json: async () => ({ videos: [video], next_cursor: null, has_more: false }) };
      }
      return { ok: true, json: async () => ({ items: [], total: 0, bills: [] }) };
    }));

    const { container } = render(<MemoryRouter initialEntries={['/videos']}><Routes><Route path="/videos" element={<WatchVideoPage />} /></Routes></MemoryRouter>);
    await screen.findByText(video.caption);
    const frame = container.querySelector('[data-video-autoplay-id="community-780"]');
    expect(frame?.getAttribute('data-video-layout')).toBe('portrait');
    expect(frame?.classList.contains('aspect-[9/16]')).toBe(true);
    expect(frame?.querySelector('button img')?.classList.contains('object-contain')).toBe(true);
  });

  it('renders Facebook reels in a centered portrait frame', async () => {
    vi.stubGlobal('fetch', vi.fn().mockImplementation((input: string) => {
      const url = String(input);
      if (url.includes('/discussions')) return Promise.resolve({ ok: true, json: async () => ({ items: [] }) });
      if (url.includes('/issues')) return Promise.resolve({ ok: true, json: async () => ({ items: [] }) });
      if (url.includes('/politics/bills')) return Promise.resolve({ ok: true, json: async () => ({ total: 0, bills: [] }) });
      return Promise.resolve({ ok: true, json: async () => ({
        videos: [makeVideo({
          caption: 'Facebook reel about Hemp & Cannabis',
          delivery: {
            ...makeVideo().delivery,
            provider: 'facebook',
            provider_video_id: '1381393410775584',
            canonical_url: 'https://www.facebook.com/reel/1381393410775584',
            source_label: 'Facebook',
            poster_url: null,
          },
          source: { url: 'https://www.facebook.com/reel/1381393410775584', publisher: 'Facebook' },
        })],
        next_cursor: null,
        has_more: false,
      }) });
    }));

    const { container } = render(<MemoryRouter initialEntries={['/videos/community-42']}><Routes><Route path="/videos/:videoId" element={<WatchVideoPage />} /></Routes></MemoryRouter>);
    expect(await screen.findByText('Facebook reel about Hemp & Cannabis')).toBeTruthy();
    const player = container.querySelector('[data-video-autoplay-id="community-42"]');
    expect(player?.getAttribute('data-video-layout')).toBe('portrait');
    expect(player?.className).toContain('aspect-[9/16]');
    expect(player?.className).toContain('max-w-[28rem]');
  });

  it('uses the reported wide dimensions when a Facebook Reel has a portrait link hint', async () => {
    const facebook = makeVideo({
      caption: 'Landscape Facebook Reel',
      delivery: {
        ...makeVideo().delivery,
        provider: 'facebook',
        provider_video_id: '1114315878292327',
        canonical_url: 'https://www.facebook.com/reel/1114315878292327',
        frame_aspect: 'portrait',
        frame_ratio: 16 / 9,
      },
    });
    vi.stubGlobal('fetch', vi.fn(async (input: string) => ({
      ok: true,
      json: async () => String(input).includes('/videos')
        ? { videos: [facebook], next_cursor: null, has_more: false }
        : { items: [] },
    })));
    const { container } = render(<MemoryRouter><WatchVideoPage /></MemoryRouter>);
    await screen.findByText(facebook.caption);
    const player = container.querySelector<HTMLElement>('[data-video-autoplay-id]');
    expect(player?.getAttribute('data-video-layout')).toBe('landscape');
    expect(player?.style.aspectRatio).toBe(`${16 / 9} / 1`);
  });

  it('keeps resolved Facebook share videos in a centered portrait frame', async () => {
    vi.stubGlobal('fetch', vi.fn().mockImplementation((input: string) => {
      const url = String(input);
      if (url.includes('/discussions')) return Promise.resolve({ ok: true, json: async () => ({ items: [] }) });
      if (url.includes('/issues')) return Promise.resolve({ ok: true, json: async () => ({ items: [] }) });
      if (url.includes('/politics/bills')) return Promise.resolve({ ok: true, json: async () => ({ total: 0, bills: [] }) });
      return Promise.resolve({ ok: true, json: async () => ({
        videos: [makeVideo({
          caption: 'Facebook video about Health Care Reform',
          delivery: {
            ...makeVideo().delivery,
            provider: 'facebook',
            provider_video_id: '1197674469801264',
            canonical_url: 'https://www.facebook.com/watch/?v=1197674469801264',
            frame_aspect: 'portrait',
            source_label: 'Facebook',
            poster_url: null,
          },
          source: { url: 'https://www.facebook.com/watch/?v=1197674469801264', publisher: 'Facebook' },
        })],
        next_cursor: null,
        has_more: false,
      }) });
    }));

    const { container } = render(<MemoryRouter initialEntries={['/videos/community-42']}><Routes><Route path="/videos/:videoId" element={<WatchVideoPage />} /></Routes></MemoryRouter>);
    expect(await screen.findByText('Facebook video about Health Care Reform')).toBeTruthy();
    const player = container.querySelector('[data-video-autoplay-id="community-42"]');
    expect(player?.getAttribute('data-video-layout')).toBe('portrait');
    expect(player?.className).toContain('aspect-[9/16]');
    expect(player?.className).toContain('max-w-[28rem]');
  });

  it('shows the Facebook player preview immediately without waiting for a poster request', async () => {
    const facebook = makeVideo({
      video_id: 'community-99',
      caption: 'Facebook reel with a resilient preview',
      media_url: 'https://www.facebook.com/reel/1381393410775584',
      discussion_post_id: 99,
      delivery: {
        ...makeVideo().delivery,
        provider: 'facebook',
        provider_video_id: '1381393410775584',
        canonical_url: 'https://www.facebook.com/reel/1381393410775584',
        source_label: 'Facebook',
        poster_url: '/videos/community/99/poster',
      },
      source: { url: 'https://www.facebook.com/reel/1381393410775584', publisher: 'Facebook' },
    });
    vi.stubGlobal('fetch', vi.fn().mockImplementation((input: string) => {
      const url = String(input);
      if (url.includes('/discussions')) return Promise.resolve({ ok: true, json: async () => ({ items: [] }) });
      if (url.includes('/issues')) return Promise.resolve({ ok: true, json: async () => ({ items: [] }) });
      if (url.includes('/politics/bills')) return Promise.resolve({ ok: true, json: async () => ({ total: 0, bills: [] }) });
      return Promise.resolve({ ok: true, json: async () => ({ videos: [makeVideo(), facebook], next_cursor: null, has_more: false }) });
    }));

    const { container } = render(<MemoryRouter initialEntries={['/videos']}><Routes><Route path="/videos" element={<WatchVideoPage />} /></Routes></MemoryRouter>);
    expect(await screen.findByText('Facebook reel with a resilient preview')).toBeTruthy();
    const card = container.querySelector('[data-video-id="community-99"]');
    const preview = card?.querySelector('[data-facebook-preview]');
    expect(preview).toBeTruthy();
    expect(card?.querySelector('img')).toBeNull();
    const previewSrc = preview?.getAttribute('src') || '';
    expect(previewSrc).toContain('autoplay=false');
    expect(previewSrc).not.toContain('autoplay=true');
  });

  it('continues an empty feed with real agenda material as a compact card', async () => {
    vi.stubGlobal('fetch', vi.fn().mockImplementation((input: string) => {
      const url = String(input);
      if (url.includes('/discussions')) return Promise.resolve({ ok: true, json: async () => ({ items: [] }) });
      if (url.includes('/issues')) return Promise.resolve({ ok: true, json: async () => ({ items: [{ slug: 'housing-rent', title: 'Housing & Rent', summary: 'Reviewed issue summary.', evidence_note: 'Reviewed evidence.', bill_count: 7 }] }) });
      return Promise.resolve({ ok: true, json: async () => ({ videos: [], next_cursor: null, has_more: false }) });
    }));
    render(<MemoryRouter initialEntries={['/videos']}><Routes><Route path="/videos" element={<WatchVideoPage />} /></Routes></MemoryRouter>);
    expect(await screen.findByText('Civic issue briefing')).toBeTruthy();
    expect(screen.getByText('Reviewed issue summary.')).toBeTruthy();
    expect(screen.getByRole('link', { name: 'View Housing & Rent agenda' }).getAttribute('href')).toBe('/issues/housing-rent');
    expect(screen.getByRole('link', { name: 'View Housing & Rent jobs' }).getAttribute('href')).toBe('/issues/housing-rent#federal-jobs');
    expect(screen.getByRole('link', { name: 'Act on Housing & Rent' }).getAttribute('href')).toBe('/act?topic=housing-rent&q=Housing+%26+Rent#act-option-petitions');
  });

  it('routes issue-only video actions to the issue agenda', async () => {
    vi.stubGlobal('fetch', vi.fn().mockImplementation((input: string) => {
      const url = String(input);
      if (url.includes('/discussions')) return Promise.resolve({ ok: true, json: async () => ({ items: [] }) });
      if (url.includes('/issues')) return Promise.resolve({ ok: true, json: async () => ({ items: [] }) });
      if (url.includes('/politics/bills')) return Promise.resolve({ ok: true, json: async () => ({ total: 0, bills: [] }) });
      return Promise.resolve({ ok: true, json: async () => ({ videos: [makeVideo({ bills: [] })], next_cursor: null, has_more: false }) });
    }));
    render(<MemoryRouter initialEntries={['/videos']}><Routes><Route path="/videos" element={<WatchVideoPage />} /><Route path="/videos/:videoId" element={<WatchVideoPage />} /></Routes></MemoryRouter>);
    expect((await screen.findByRole('link', { name: 'View Housing & Rent agenda' })).getAttribute('href')).toBe('/issues/housing-rent');
    expect(screen.getByRole('link', { name: 'View Housing & Rent jobs' }).getAttribute('href')).toBe('/issues/housing-rent#federal-jobs');
    expect(screen.queryByRole('link', { name: /Contact reps about/i })).toBeNull();
  });

  it('deduplicates community and reviewed records for the same source video', async () => {
    vi.stubGlobal('fetch', vi.fn().mockImplementation((input: string) => {
      const url = String(input);
      if (url.includes('/discussions')) return Promise.resolve({ ok: true, json: async () => ({ items: [] }) });
      if (url.includes('/issues')) return Promise.resolve({ ok: true, json: async () => ({ items: [] }) });
      if (url.includes('/politics/bills')) return Promise.resolve({ ok: true, json: async () => ({ total: 0, bills: [] }) });
      return Promise.resolve({ ok: true, json: async () => ({ videos: [makeVideo(), makeVideo({ video_id: 'reviewed-housing', content_origin: 'reviewed' })], next_cursor: null, has_more: false }) });
    }));
    const { container } = render(<MemoryRouter initialEntries={['/videos']}><Routes><Route path="/videos" element={<WatchVideoPage />} /><Route path="/videos/:videoId" element={<WatchVideoPage />} /></Routes></MemoryRouter>);
    await screen.findByText('A civic video about housing policy');
    expect(container.querySelectorAll('[data-video-id]')).toHaveLength(1);
  });

  it('filters the complete mixed feed by topic through the URL-backed selector', async () => {
    const immigrationVideo = makeVideo({
      video_id: 'community-84',
      caption: 'A civic video about immigration policy',
      issue: { slug: 'immigration', title: 'Immigration' },
    });
    let resolveImmigrationVideos: ((value: { ok: boolean; json: () => Promise<unknown> }) => void) | undefined;
    const fetchMock = vi.fn().mockImplementation((input: string) => {
      const url = String(input);
      if (url.includes('/discussions')) return Promise.resolve({ ok: true, json: async () => ({ items: [] }) });
      if (url.includes('/issues')) return Promise.resolve({ ok: true, json: async () => ({ items: [{ slug: 'immigration', title: 'Immigration' }] }) });
      if (url.includes('/politics/bills')) return Promise.resolve({ ok: true, json: async () => ({ total: 0, bills: [] }) });
      if (url.includes('/feed/government')) return Promise.resolve({ ok: true, json: async () => ({ items: [], next_offset: null, has_more: false }) });
      if (url.includes('/videos?') && url.includes('issue_slug=immigration')) return new Promise((resolve) => { resolveImmigrationVideos = resolve; });
      return Promise.resolve({ ok: true, json: async () => ({ videos: [makeVideo()], next_cursor: null, has_more: false }) });
    });
    vi.stubGlobal('fetch', fetchMock);
    render(<MemoryRouter initialEntries={['/videos']}><Routes><Route path="/" element={<WatchVideoPage />} /><Route path="/videos" element={<WatchVideoPage />} /></Routes></MemoryRouter>);
    const selector = await screen.findByRole('button', { name: 'Choose feed topic from Housing & Rent' });
    fireEvent.click(selector);
    expect(screen.getByRole('listbox', { name: 'Feed topics' })).toBeTruthy();
    expect(fetchMock.mock.calls.some(([input]) => String(input).includes('issue_slug=immigration'))).toBe(false);
    document.documentElement.scrollLeft = 48;
    document.body.scrollLeft = 48;
    fireEvent.click(await screen.findByRole('option', { name: 'Immigration' }));
    await waitFor(() => expect(fetchMock.mock.calls.some(([input]) => String(input).includes('issue_slug=immigration'))).toBe(true));
    expect(screen.queryByRole('status', { name: 'Loading feed' })).toBeNull();
    expect(screen.getByText('A civic video about housing policy')).toBeTruthy();
    expect(screen.getByRole('status', { name: 'Updating feed topic' })).toBeTruthy();
    await act(async () => {
      resolveImmigrationVideos?.({ ok: true, json: async () => ({ videos: [immigrationVideo], next_cursor: null, has_more: false }) });
    });
    expect(await screen.findByText('A civic video about immigration policy')).toBeTruthy();
    expect(screen.queryByRole('status', { name: 'Updating feed topic' })).toBeNull();
    await waitFor(() => {
      expect(document.documentElement.scrollLeft).toBe(0);
      expect(document.body.scrollLeft).toBe(0);
    });
    expect(window.scrollTo).toHaveBeenCalledWith({ top: window.scrollY, left: 0, behavior: 'auto' });
  });

  it('autoplays only a visible player and unloads it when the frame leaves the viewport', async () => {
    vi.stubGlobal('fetch', vi.fn().mockImplementation((input: string) => {
      const url = String(input);
      if (url.includes('/discussions')) return Promise.resolve({ ok: true, json: async () => ({ items: [post] }) });
      if (url.includes('/issues')) return Promise.resolve({ ok: true, json: async () => ({ items: [] }) });
      if (url.includes('/politics/bills')) return Promise.resolve({ ok: true, json: async () => ({ total: 0, bills: [] }) });
      return Promise.resolve({ ok: true, json: async () => ({ videos: [makeVideo(), makeVideo({
        video_id: 'community-43',
        caption: 'A second video in the viewport',
        discussion_post_id: 43,
        delivery: { ...makeVideo().delivery, provider_video_id: 'abcdefghijk', canonical_url: 'https://www.youtube.com/watch?v=abcdefghijk' },
      })], next_cursor: null, has_more: false }) });
    }));
    let visibleCard: 'post' | 'video' = 'post';
    let videoTop = 120;
    const rect = (top: number, bottom: number) => ({ x: 0, y: top, width: 740, height: bottom - top, top, right: 740, bottom, left: 0, toJSON: () => ({}) });
    vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockImplementation(function (this: HTMLElement) {
      if (this.hasAttribute('data-feed-autoplay-media')) return rect(videoTop, videoTop + 240);
      if (this.dataset.feedPostId) return visibleCard === 'post' ? rect(40, 700) : rect(-700, -40);
      if (this.dataset.videoId) return visibleCard === 'video' ? rect(40, 700) : rect(720, 1320);
      return rect(0, 0);
    });
    vi.spyOn(window, 'requestAnimationFrame').mockImplementation((callback) => window.setTimeout(() => callback(0), 0));
    vi.spyOn(window, 'cancelAnimationFrame').mockImplementation((handle) => window.clearTimeout(handle));
    const scrollSpy = HTMLElement.prototype.scrollIntoView as ReturnType<typeof vi.fn>;

    render(<MemoryRouter initialEntries={['/videos']}><RouteProbe /><Routes><Route path="/videos" element={<WatchVideoPage />} /><Route path="/videos/:videoId" element={<WatchVideoPage />} /></Routes></MemoryRouter>);
    await screen.findByText('A second video in the viewport');
    expect(screen.getByTestId('route-probe').textContent).toBe('/videos');
    expect(document.querySelectorAll('iframe')).toHaveLength(0);
    expect(scrollSpy).not.toHaveBeenCalled();

    visibleCard = 'video';
    fireEvent.scroll(window);
    await waitFor(() => expect(screen.getByTestId('route-probe').textContent).toBe('/videos'));
    await waitFor(() => expect(document.querySelectorAll('iframe')).toHaveLength(1));
    expect(scrollSpy).not.toHaveBeenCalled();
    expect(document.querySelector('iframe')?.getAttribute('src')).toContain('mute=1');

    videoTop = window.innerHeight + 100;
    fireEvent.scroll(window);
    await waitFor(() => expect(document.querySelectorAll('iframe')).toHaveLength(0));

    fireEvent.scroll(window);
    fireEvent.scroll(window);
    await new Promise((resolve) => window.setTimeout(resolve, 10));
    expect(screen.getByTestId('route-probe').textContent).toBe('/videos');
    expect(scrollSpy).not.toHaveBeenCalled();
  });
  it('loads ten mixed records first and paginates videos and community posts together', async () => {
    let intersect: ((entries: Array<{ isIntersecting: boolean }>) => void) | undefined;
    vi.stubGlobal('IntersectionObserver', class {
      constructor(private callback: (entries: Array<{ isIntersecting: boolean }>) => void) {}
      observe(target: Element) { if (target.getAttribute('aria-live') === 'polite') intersect = this.callback; }
      disconnect() {}
    });
    const fetchMock = vi.fn().mockImplementation((input: string) => {
      const url = String(input);
      if (url.includes('/discussions')) {
        const secondPage = url.includes('offset=1');
        const thirdPage = url.includes('offset=2');
        return Promise.resolve({ ok: true, json: async () => ({ total: 8, items: thirdPage ? [{ ...post, id: 9, body: 'Third page community post.', created_at: '2026-12-04T00:00:00Z' }] : secondPage ? [{ ...post, id: 8, body: 'Second page community post.' }] : [post] }) });
      }
      if (url.includes('/issues')) return Promise.resolve({ ok: true, json: async () => ({ items: [] }) });
      if (url.includes('/politics/bills')) return Promise.resolve({ ok: true, json: async () => ({ total: 0, bills: [] }) });
      if (url.includes('cursor=next-page')) return Promise.resolve({ ok: true, json: async () => ({ videos: [makeVideo({ video_id: 'community-43', published_at: '2026-12-01T00:00:00Z', delivery: { ...makeVideo().delivery, provider_video_id: 'next-video' } })], next_cursor: null, has_more: false }) });
      return Promise.resolve({ ok: true, json: async () => ({ videos: [makeVideo()], next_cursor: 'next-page', has_more: true }) });
    });
    vi.stubGlobal('fetch', fetchMock);

    const { container } = render(<MemoryRouter initialEntries={['/videos']}><Routes><Route path="/videos" element={<WatchVideoPage />} /><Route path="/videos/:videoId" element={<WatchVideoPage />} /></Routes></MemoryRouter>);
    await screen.findByText(post.body);
    expect(fetchMock.mock.calls.some(([input]) => String(input).includes('/videos?limit=6'))).toBe(true);
    expect(fetchMock.mock.calls.some(([input]) => String(input).includes('/discussions') && String(input).includes('offset=0') && String(input).includes('limit=4'))).toBe(true);

    expect(screen.queryByRole('button', { name: /load more/i })).toBeNull();
    await act(async () => { intersect?.([{ isIntersecting: true }]); });
    await waitFor(() => expect(fetchMock.mock.calls.some(([input]) => String(input).includes('cursor=next-page'))).toBe(true));
    await waitFor(() => expect(fetchMock.mock.calls.some(([input]) => String(input).includes('/discussions') && String(input).includes('offset=1') && String(input).includes('limit=4'))).toBe(true));
    expect(await screen.findByText('Second page community post.')).toBeTruthy();
    const stableIds = Array.from(container.querySelectorAll<HTMLElement>('[data-feed-post-id], [data-video-id]'))
      .map((node) => node.dataset.feedPostId ? `post-${node.dataset.feedPostId}` : `video-${node.dataset.videoId}`);
    expect(stableIds).toEqual(['post-7', 'video-community-42', 'video-community-43', 'post-8']);

    await act(async () => { intersect?.([{ isIntersecting: true }]); });
    expect(await screen.findByText('Third page community post.')).toBeTruthy();
    const stableIdsAfterThirdPage = Array.from(container.querySelectorAll<HTMLElement>('[data-feed-post-id], [data-video-id]'))
      .map((node) => node.dataset.feedPostId ? `post-${node.dataset.feedPostId}` : `video-${node.dataset.videoId}`);
    expect(stableIdsAfterThirdPage).toEqual(['post-7', 'video-community-42', 'video-community-43', 'post-8', 'post-9']);
  });

  it('renders a continuation together below previously displayed cards when the reader scrolls', async () => {
    window.localStorage.setItem('wtp-feed-seen-v1:guest', JSON.stringify(['post:7']));
    const newPost = { ...post, id: 88, body: 'New discussion in the continuation' };
    const newVideo = makeVideo({ video_id: 'community-89', discussion_post_id: 89, caption: 'New video in the continuation', delivery: { ...makeVideo().delivery, provider_video_id: 'next-video' } });
    let finishVideos!: (response: { ok: boolean; json: () => Promise<unknown> }) => void;
    const pendingVideos = new Promise<{ ok: boolean; json: () => Promise<unknown> }>((resolve) => { finishVideos = resolve; });
    const response = (payload: unknown) => ({ ok: true, json: async () => payload });
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes('cursor=next-page')) return pendingVideos;
      if (url.includes('/discussions')) {
        return response({ total: 2, items: url.includes('offset=1') ? [newPost] : [post] });
      }
      if (url.includes('/issues') || url.includes('/feed/government')) return response({ items: [] });
      return response({ videos: [makeVideo()], next_cursor: 'next-page', has_more: true });
    });
    vi.stubGlobal('fetch', fetchMock);
    const originalScrollY = Object.getOwnPropertyDescriptor(window, 'scrollY')!;
    try {
      render(<MemoryRouter><WatchVideoPage /></MemoryRouter>);
      await screen.findByText(post.body);
      await waitFor(() => expect(fetchMock.mock.calls.some(([url]) => String(url).includes('offset=1'))).toBe(true));
      expect(screen.queryByText(newPost.body)).toBeNull();

      Object.defineProperty(window, 'scrollY', { configurable: true, value: 640 });
      await act(async () => finishVideos(response({ videos: [newVideo], next_cursor: null, has_more: false })));

      const earlier = document.querySelector('[data-feed-post-id="7"]')!;
      const discussion = document.querySelector('[data-feed-post-id="88"]')!;
      const video = document.querySelector('[data-video-id="community-89"]')!;
      expect(earlier.compareDocumentPosition(discussion) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
      expect(earlier.compareDocumentPosition(video) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
      expect(screen.getByRole('status', { name: 'Earlier posts' })).toBeTruthy();
    } finally {
      Object.defineProperty(window, 'scrollY', originalScrollY);
    }
  });

  it('stops a hung continuation request and keeps content returned by the healthy feed source', async () => {
    let intersect: ((entries: Array<{ isIntersecting: boolean }>) => void) | undefined;
    vi.stubGlobal('IntersectionObserver', class {
      constructor(private callback: (entries: Array<{ isIntersecting: boolean }>) => void) {}
      observe(target: Element) { if (target.getAttribute('aria-live') === 'polite') intersect = this.callback; }
      disconnect() {}
    });
    const fetchMock = vi.fn().mockImplementation((input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.includes('/discussions')) {
        const continuation = url.includes('offset=1');
        return Promise.resolve({ ok: true, json: async () => ({
          total: 2,
          limit: 4,
          offset: continuation ? 1 : 0,
          items: continuation ? [{ ...post, id: 8, body: 'Community post loaded while videos timed out.' }] : [post],
        }) });
      }
      if (url.includes('cursor=hung-page')) {
        return new Promise((_resolve, reject) => init?.signal?.addEventListener('abort', () => reject(new DOMException('Aborted', 'AbortError'))));
      }
      if (url.includes('/issues')) return Promise.resolve({ ok: true, json: async () => ({ items: [] }) });
      if (url.includes('/politics/bills')) return Promise.resolve({ ok: true, json: async () => ({ total: 0, bills: [] }) });
      return Promise.resolve({ ok: true, json: async () => ({ videos: [makeVideo()], next_cursor: 'hung-page', has_more: true }) });
    });
    vi.stubGlobal('fetch', fetchMock);

    render(<MemoryRouter initialEntries={['/videos']}><Routes><Route path="/videos" element={<WatchVideoPage />} /></Routes></MemoryRouter>);
    await screen.findByText(post.body);
    vi.useFakeTimers();

    await act(async () => { intersect?.([{ isIntersecting: true }]); });
    expect(screen.getByText('Loading')).toBeTruthy();
    await act(async () => {
      vi.advanceTimersByTime(12_000);
      await Promise.resolve();
      await Promise.resolve();
    });

    expect(screen.getByText('Community post loaded while videos timed out.')).toBeTruthy();
    expect(screen.getByText('Loading more posts took too long. Try again.')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Try again' })).toBeTruthy();
  });

  it('turns a pasted TikTok share URL into a thumbnail preview card', async () => {
    const tiktokUrl = 'https://www.tiktok.com/t/ZPNCsyELV/';
    vi.stubGlobal('fetch', vi.fn().mockImplementation((input: string) => {
      const url = String(input);
      if (url.includes('/discussions')) return Promise.resolve({ ok: true, json: async () => ({ total: 1, items: [{ ...post, id: 688, body: tiktokUrl }] }) });
      if (url.includes('/issues')) return Promise.resolve({ ok: true, json: async () => ({ items: [] }) });
      if (url.includes('/politics/bills')) return Promise.resolve({ ok: true, json: async () => ({ total: 0, bills: [] }) });
      return Promise.resolve({ ok: true, json: async () => ({ videos: [], next_cursor: null, has_more: false }) });
    }));

    const { container } = render(<MemoryRouter initialEntries={['/videos?post=688']}><Routes><Route path="/videos" element={<WatchVideoPage />} /></Routes></MemoryRouter>);
    const preview = await screen.findByRole('link', { name: 'Open TikTok video' });
    expect(preview.getAttribute('href')).toBe(tiktokUrl);
    expect(screen.queryByText(tiktokUrl)).toBeNull();
    expect(preview.querySelector('img')?.getAttribute('src')).toContain('/videos/tiktok/poster?url=');
    expect(container.querySelector('[data-feed-post-id="688"]')).toBeTruthy();
  });

  it('routes a resolved TikTok community video into the optimized WeThePeople player when its video card is not in the current page', async () => {
    mockVisibleVideoFrame();
    const tiktokUrl = 'https://www.tiktok.com/@creator/video/7718245373420031263';
    const tiktokPost = {
      ...post,
      id: 897,
      body: 'Shared a TikTok video.',
      video_link: {
        provider: 'tiktok' as const,
        provider_video_id: '7718245373420031263',
        canonical_url: tiktokUrl,
      },
    };
    vi.stubGlobal('fetch', vi.fn().mockImplementation((input: string) => {
      const url = String(input);
      if (url.endsWith('/videos/community-897')) return Promise.resolve({ ok: true, json: async () => makeVideo({
        video_id: 'community-897',
        creator_label: 'ilusha42',
        creator_user_id: 1,
        caption: 'Shared a TikTok video.',
        media_url: tiktokUrl,
        delivery: {
          ...makeVideo().delivery,
          provider: 'tiktok',
          provider_video_id: '7718245373420031263',
          canonical_url: tiktokUrl,
          source_label: 'TikTok',
        },
        source: { url: tiktokUrl, publisher: 'TikTok' },
        discussion_post_id: 897,
      }) });
      if (url.includes('/discussions')) return Promise.resolve({ ok: true, json: async () => ({ total: 1, items: [tiktokPost] }) });
      if (url.includes('/issues')) return Promise.resolve({ ok: true, json: async () => ({ items: [] }) });
      if (url.includes('/politics/bills')) return Promise.resolve({ ok: true, json: async () => ({ total: 0, bills: [] }) });
      return Promise.resolve({ ok: true, json: async () => ({ videos: [], next_cursor: null, has_more: false }) });
    }));

    const { container } = render(<MemoryRouter initialEntries={['/?author=1&name=ilusha42']}><RouteProbe /><Routes><Route path="/" element={<WatchVideoPage />} /><Route path="/watch/:videoId" element={<WatchVideoPage />} /></Routes></MemoryRouter>);
    const play = await screen.findByRole('link', { name: 'Play TikTok video on WeThePeople' });
    expect(play.getAttribute('href')).toBe('/watch/community-897');
    expect(play.getAttribute('target')).toBeNull();
    expect(screen.queryByRole('link', { name: 'Open TikTok video' })).toBeNull();
    fireEvent.click(play);
    await waitFor(() => expect(screen.getByTestId('route-probe').textContent).toBe('/watch/community-897'));
    await waitFor(() => expect(container.querySelector('[data-video-id="community-897"]')).not.toBeNull());
    await waitFor(() => expect(container.querySelector('iframe')?.getAttribute('src')).toContain('/player/v1/7718245373420031263'));
  });

  it('renders a resolved TikTok photo post in the official image-post player', async () => {
    const photoPost = {
      ...post,
      id: 778,
      body: 'Shared a TikTok post.',
      video_link: {
        provider: 'tiktok' as const,
        provider_video_id: '7717984928373165333',
        canonical_url: 'https://www.tiktok.com/@al_pachinohimselff/photo/7717984928373165333',
      },
    };
    vi.stubGlobal('fetch', vi.fn().mockImplementation((input: string) => {
      const url = String(input);
      if (url.includes('/discussions')) return Promise.resolve({ ok: true, json: async () => ({ total: 1, items: [photoPost] }) });
      if (url.includes('/issues')) return Promise.resolve({ ok: true, json: async () => ({ items: [] }) });
      if (url.includes('/politics/bills')) return Promise.resolve({ ok: true, json: async () => ({ total: 0, bills: [] }) });
      return Promise.resolve({ ok: true, json: async () => ({ videos: [], next_cursor: null, has_more: false }) });
    }));

    const { container } = render(<MemoryRouter initialEntries={['/videos?post=778']}><Routes><Route path="/videos" element={<WatchVideoPage />} /></Routes></MemoryRouter>);
    const frame = await screen.findByTitle('TikTok photo post shared by Elena Morales');
    expect(frame.getAttribute('src')).toContain('/player/v1/7717984928373165333');
    expect(container.querySelector('[data-social-post="tiktok-photo"]')).not.toBeNull();
    const card = container.querySelector('[data-feed-post-id="778"]');
    const commentPreview = card?.querySelector('[aria-label="WeThePeople comment previews"]');
    const postText = screen.getByText('Shared a TikTok post.');
    expect(card).toBeTruthy();
    expect(commentPreview).toBeTruthy();
    expect(Boolean(commentPreview && (postText.compareDocumentPosition(commentPreview) & Node.DOCUMENT_POSITION_FOLLOWING))).toBe(true);
    expect(Boolean(commentPreview && (frame.compareDocumentPosition(commentPreview) & Node.DOCUMENT_POSITION_FOLLOWING))).toBe(true);
  });

  it('turns a pasted YouTube share URL into a thumbnail preview card', async () => {
    const youtubeUrl = 'https://youtu.be/maODCSHgPww';
    vi.stubGlobal('fetch', vi.fn().mockImplementation((input: string) => {
      const url = String(input);
      if (url.includes('/discussions')) return Promise.resolve({ ok: true, json: async () => ({ total: 1, items: [{ ...post, id: 689, body: youtubeUrl }] }) });
      if (url.includes('/issues')) return Promise.resolve({ ok: true, json: async () => ({ items: [] }) });
      if (url.includes('/politics/bills')) return Promise.resolve({ ok: true, json: async () => ({ total: 0, bills: [] }) });
      return Promise.resolve({ ok: true, json: async () => ({ videos: [], next_cursor: null, has_more: false }) });
    }));

    const { container } = render(<MemoryRouter initialEntries={['/videos?post=689']}><Routes><Route path="/videos" element={<WatchVideoPage />} /></Routes></MemoryRouter>);
    const preview = await screen.findByRole('link', { name: 'Open YouTube video' });
    expect(preview.getAttribute('href')).toBe(youtubeUrl);
    expect(screen.queryByText(youtubeUrl)).toBeNull();
    expect(preview.querySelector('img')?.getAttribute('src')).toContain('/videos/youtube/poster?url=');
    expect(container.querySelector('[data-feed-post-id="689"]')).toBeTruthy();
  });

  it('searches past a seen first page and automatically continues into older posts', async () => {
    const seenOfficial = {
      id: 'lobbying:dell-q2', event_type: 'lobbying_filing', label: 'Lobbying disclosure',
      headline: 'Dell Technologies reported $1,490,000 in lobbying activity',
      summary: 'Federal lobbying disclosure for Q2.', occurred_at: '2026-11-29T00:00:00Z',
      issue: { slug: 'ai-safety', title: 'AI Safety' }, source_label: 'Senate LDA filing',
      source_url: 'https://lda.senate.gov/', importance: 80,
    };
    const unseenOfficial = { ...seenOfficial, id: 'lobbying:unseen', headline: 'A different unread official filing' };
    window.localStorage.setItem('wtp-feed-seen-v1:guest', JSON.stringify(['post:7', `government:${seenOfficial.id}`]));
    const unseenPost = {
      ...post,
      id: 8,
      body: 'An older post this member has not seen yet.',
      created_at: '2026-11-27T00:00:00Z',
      updated_at: '2026-11-27T00:00:00Z',
    };
    vi.stubGlobal('fetch', vi.fn().mockImplementation((input: string) => {
      const url = String(input);
      if (url.includes('/discussions')) {
        const offset = Number(new URL(url, 'https://example.test').searchParams.get('offset') || '0');
        return Promise.resolve({ ok: true, json: async () => ({ total: 2, items: offset > 0 ? [unseenPost] : [post] }) });
      }
      if (url.includes('/issues')) return Promise.resolve({ ok: true, json: async () => ({ items: [] }) });
      if (url.includes('/politics/bills')) return Promise.resolve({ ok: true, json: async () => ({ total: 0, bills: [] }) });
      if (url.includes('/feed/government')) {
        const offset = Number(new URL(url, 'https://example.test').searchParams.get('offset') || '0');
        return Promise.resolve({ ok: true, json: async () => ({ items: offset ? [unseenOfficial] : [seenOfficial], next_offset: offset ? null : 1, has_more: !offset }) });
      }
      return Promise.resolve({ ok: true, json: async () => ({ videos: [], next_cursor: null, has_more: false }) });
    }));

    render(<MemoryRouter initialEntries={['/videos']}><Routes><Route path="/videos" element={<WatchVideoPage />} /></Routes></MemoryRouter>);

    expect(await screen.findByText(unseenPost.body)).toBeTruthy();
    expect(await screen.findByText(post.body)).toBeTruthy();
    const appendedCard = document.querySelector('[data-feed-post-id="8"]');
    expect(appendedCard).toBeTruthy();
    const caughtUp = await screen.findByRole('status', { name: 'Caught up on new posts' });
    expect(caughtUp.textContent).toContain('Earlier posts below');
    expect(screen.queryByRole('button', { name: 'Show earlier posts' })).toBeNull();
    const earlierCard = document.querySelector('[data-feed-post-id="7"]');
    expect(Boolean(caughtUp.compareDocumentPosition(earlierCard!) & Node.DOCUMENT_POSITION_FOLLOWING)).toBe(true);
    expect(Boolean(appendedCard!.compareDocumentPosition(caughtUp) & Node.DOCUMENT_POSITION_FOLLOWING)).toBe(true);
    const newOfficialCard = document.querySelector(`[data-official-event-id="${unseenOfficial.id}"]`);
    const dellCard = document.querySelector(`[data-official-event-id="${seenOfficial.id}"]`);
    expect(newOfficialCard).toBeTruthy();
    expect(dellCard).toBeTruthy();
    expect(Boolean(newOfficialCard!.compareDocumentPosition(caughtUp) & Node.DOCUMENT_POSITION_FOLLOWING)).toBe(true);
    expect(Boolean(caughtUp.compareDocumentPosition(dellCard!) & Node.DOCUMENT_POSITION_FOLLOWING)).toBe(true);
  });

});






