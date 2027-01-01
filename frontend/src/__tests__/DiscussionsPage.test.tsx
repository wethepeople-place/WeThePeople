import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';

import DiscussionsPage from '../pages/DiscussionsPage';

vi.mock('../api/civic', async (importOriginal) => ({
  ...await importOriginal<typeof import('../api/civic')>(),
  checkDiscussionLink: vi.fn().mockResolvedValue({ duplicate: false, post_id: null }),
}));

let authenticated = false;
vi.mock('../contexts/AuthContext', () => ({ useAuth: () => ({ isAuthenticated: authenticated }) }));

describe('DiscussionsPage', () => {
  beforeEach(() => {
    authenticated = false;
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: true, json: async () => ({ total: 0, limit: 20, offset: 0, items: [] }) }));
  });
  afterEach(() => vi.unstubAllGlobals());

  it('settles an empty public feed and points people to its composer', async () => {
    render(<MemoryRouter><DiscussionsPage /></MemoryRouter>);
    await waitFor(() => expect(screen.getByText('No discussions here yet')).toBeTruthy());
    expect(screen.queryByLabelText('Loading latest discussions')).toBeNull();
    expect(screen.getByRole('link', { name: 'Start a discussion' }).getAttribute('href')).toBe('/discuss?compose=1#composer');
    expect(screen.getAllByRole('heading', { name: 'Discussions' })).toHaveLength(1);
    expect(screen.queryByRole('navigation', { name: 'Participation destinations' })).toBeNull();
    expect(vi.mocked(fetch).mock.calls[0][0].toString()).toContain('content=discussions');
  });

  it('requests and preserves issue context', async () => {
    render(<MemoryRouter initialEntries={['/discuss?issue=housing-rent']}><DiscussionsPage /></MemoryRouter>);
    await waitFor(() => expect(screen.getByText('No discussions here yet')).toBeTruthy());
    expect(vi.mocked(fetch).mock.calls[0][0].toString()).toContain('issue_slug=housing-rent');
    expect(screen.getByRole('link', { name: 'Return to official issue evidence' }).getAttribute('href')).toBe('/issues/housing-rent');
  });

  it('keeps proposals in their own destination', async () => {
    render(<MemoryRouter initialEntries={['/proposals?issue=housing-rent']}><DiscussionsPage /></MemoryRouter>);
    await waitFor(() => expect(screen.getByRole('heading', { name: 'Proposals' })).toBeTruthy());
    expect(screen.queryByRole('navigation', { name: 'Participation destinations' })).toBeNull();
    expect(vi.mocked(fetch).mock.calls[0][0].toString()).toContain('content=proposals');
  });

  it('offers one composer that accepts text or a social link without extra steps', async () => {
    authenticated = true;
    vi.mocked(fetch)
      .mockResolvedValueOnce({ ok: true, json: async () => ({ total: 0, limit: 20, offset: 0, items: [] }) } as Response);
    render(<MemoryRouter><DiscussionsPage /></MemoryRouter>);
    const message = screen.getByLabelText('Create a post');
    expect(screen.getByRole('button', { name: 'Post' }).hasAttribute('disabled')).toBe(true);
    fireEvent.change(message, { target: { value: 'A text-only civic post' } });
    expect(screen.getByRole('button', { name: 'Post' }).hasAttribute('disabled')).toBe(false);
    expect(message.getAttribute('placeholder')).toContain('paste a link');
    expect(screen.queryByRole('button', { name: 'Add link' })).toBeNull();
    expect(screen.queryByRole('button', { name: 'Video link' })).toBeNull();
    expect(screen.queryByRole('combobox', { name: 'Agenda issue' })).toBeNull();
    expect(screen.queryByLabelText(/Your note/)).toBeNull();
    vi.mocked(fetch).mockResolvedValueOnce({ ok: true, json: async () => ({
      provider: 'tiktok', canonical_url: 'https://www.tiktok.com/@person/video/7679228789091519757',
      suggested_issue: { slug: 'housing-rent', title: 'Housing & Rent', score: 6 },
      alternatives: [], confidence: 'high', metadata_available: true,
    }) } as Response);
    fireEvent.change(message, { target: { value: 'https://www.tiktok.com/@person/video/7679228789091519757' } });
    await waitFor(() => expect(screen.getByText(/Filed automatically under/)).toBeTruthy(), { timeout: 2000 });
    expect(screen.getByText('Housing & Rent')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Post' })).toBeTruthy();
    vi.mocked(fetch).mockResolvedValueOnce({ ok: true, json: async () => ({
      id: 10, moderation_status: 'published', message: 'Posted',
    }) } as Response);
    vi.mocked(fetch).mockResolvedValueOnce({ ok: true, json: async () => ({
      total: 1, limit: 20, offset: 0, items: [{
        id: 10, body: 'Shared a Tiktok video.', author: { id: 2, display_name: 'You' },
        moderation_status: 'published', reply_count: 0, created_at: '2026-08-30T10:48:01Z', updated_at: '2026-08-30T10:48:01Z',
        attachments: [{ type: 'issue', reference_id: 'housing-rent', label: 'Housing & Rent evidence' }],
        video_link: { provider: 'tiktok', provider_video_id: '7679228789091519757', canonical_url: 'https://www.tiktok.com/@person/video/7679228789091519757' },
        reactions: { like: 0, insightful: 0, disagree: 0 }, viewer_reactions: [], viewer_bookmarked: false,
      }],
    }) } as Response);
    fireEvent.click(screen.getByRole('button', { name: 'Post' }));
    expect(await screen.findByText('Video shared in Videos.')).toBeTruthy();
  });

  it('renders a chronological civic post card with public counts', async () => {
    vi.mocked(fetch).mockResolvedValueOnce({
      ok: true,
      json: async () => ({ total: 1, limit: 20, offset: 0, items: [{
        id: 7, body: 'What should Congress do next?', author: { id: 2, display_name: 'Civic neighbor' },
        moderation_status: 'published', reply_count: 1, created_at: '2026-08-09T00:00:00Z', updated_at: '2026-08-09T00:00:00Z',
        attachments: [{ type: 'issue', reference_id: 'housing-rent', label: 'Housing & Rent evidence' }],
        reactions: { like: 2, insightful: 1, disagree: 0 }, viewer_reactions: [], viewer_bookmarked: false,
      }] }),
    } as Response);
    render(<MemoryRouter><DiscussionsPage /></MemoryRouter>);
    await waitFor(() => expect(screen.getByText('What should Congress do next?')).toBeTruthy());
    expect(screen.getByRole('link', { name: 'About Housing & Rent' }).getAttribute('href')).toBe('/issues/housing-rent');
    expect(screen.getByText('Civic neighbor')).toBeTruthy();
    const replyLink = screen.getByRole('link', { name: 'Sign in to reply' });
    expect(replyLink.getAttribute('href')).toBe('/login?next=%2Fdiscuss%2F7%2Freply');
    expect(replyLink.textContent).toContain('1');
    expect(screen.getByRole('link', { name: 'Sign in to like' }).textContent).toContain('2');
  });

  it('keeps recent posts on top by default and sorts by real engagement', async () => {
    const post = (id: number, body: string, created_at: string, reply_count: number, like: number, insightful: number) => ({
      id, body, author: { id, display_name: `Neighbor ${id}` }, moderation_status: 'published', reply_count, created_at, updated_at: created_at,
      attachments: [], reactions: { like, insightful, disagree: 0 }, viewer_reactions: [], viewer_bookmarked: false,
    });
    vi.mocked(fetch).mockResolvedValueOnce({ ok: true, json: async () => ({ total: 3, limit: 20, offset: 0, items: [
      post(1, 'Older popular post', '2026-08-01T00:00:00Z', 1, 8, 2),
      post(2, 'Newest post', '2026-08-30T00:00:00Z', 0, 0, 0),
      post(3, 'Most discussed post', '2026-08-15T00:00:00Z', 9, 1, 0),
    ] }) } as Response);
    render(<MemoryRouter><DiscussionsPage /></MemoryRouter>);
    const feed = await screen.findByLabelText('Latest civic discussions');
    expect(feed.textContent?.indexOf('Newest post')).toBeLessThan(feed.textContent?.indexOf('Older popular post') || 0);
    fireEvent.change(screen.getByLabelText('Sort'), { target: { value: 'popular' } });
    expect(feed.textContent?.indexOf('Older popular post')).toBeLessThan(feed.textContent?.indexOf('Newest post') || 0);
    fireEvent.change(screen.getByLabelText('Sort'), { target: { value: 'discussed' } });
    expect(feed.textContent?.indexOf('Most discussed post')).toBeLessThan(feed.textContent?.indexOf('Newest post') || 0);
  });

  it('labels server-identified synthetic records as a visual demo', async () => {
    vi.mocked(fetch).mockResolvedValueOnce({
      ok: true,
      json: async () => ({ total: 1, limit: 20, offset: 0, items: [{
        id: 8, body: 'Lorem ipsum. [Demo discussion]',
        author: { id: 9, display_name: 'Test User 01 (Demo)', is_demo: true },
        moderation_status: 'published', reply_count: 2, created_at: '2026-08-18T18:00:00Z', updated_at: '2026-08-18T18:00:00Z',
        attachments: [], reactions: { like: 1, insightful: 0, disagree: 0 }, viewer_reactions: [], viewer_bookmarked: false,
      }] }),
    } as Response);
    render(<MemoryRouter><DiscussionsPage /></MemoryRouter>);
    await waitFor(() => expect(screen.getByRole('note').textContent).toContain('not real civic participation'));
    expect(screen.getByText('Demo')).toBeTruthy();
  });

  it('recognizes a supported provider URL pasted directly into the main composer', async () => {
    authenticated = true;
    vi.mocked(fetch)
      .mockResolvedValueOnce({ ok: true, json: async () => ({ total: 0, limit: 20, offset: 0, items: [] }) } as Response);
    render(<MemoryRouter><DiscussionsPage /></MemoryRouter>);
    const message = await screen.findByLabelText('Create a post');
    vi.mocked(fetch).mockResolvedValueOnce({ ok: true, json: async () => ({
      provider: 'tiktok', canonical_url: 'https://www.tiktok.com/@person/video/7579560442230508831',
      suggested_issue: { slug: 'housing-rent', title: 'Housing & Rent', score: 6 },
      alternatives: [], confidence: 'high', metadata_available: true,
    }) } as Response);
    fireEvent.change(message, { target: { value: 'https://www.tiktok.com/@person/video/7579560442230508831?tracking=1' } });
    await waitFor(() => expect(screen.getByText(/Filed automatically under/)).toBeTruthy(), { timeout: 2000 });
    vi.mocked(fetch).mockResolvedValueOnce({ ok: true, json: async () => ({ id: 11, moderation_status: 'published', message: 'Posted' }) } as Response);
    vi.mocked(fetch).mockResolvedValueOnce({ ok: true, json: async () => ({ total: 0, limit: 20, offset: 0, items: [] }) } as Response);
    fireEvent.click(screen.getByRole('button', { name: 'Post' }));
    expect(await screen.findByText('Video shared in Videos.')).toBeTruthy();
    const [, request] = vi.mocked(fetch).mock.calls.find(([url, options]) => options?.method === 'POST' && new URL(String(url)).pathname.endsWith('/discussions')) || [];
    const payload = JSON.parse(String(request?.body));
    expect(payload.video_url).toContain('tiktok.com/@person/video/7579560442230508831');
    expect(payload.body).toBe('');
  });

  it('renders ordinary HTTPS links as safe external links', async () => {
    vi.mocked(fetch).mockResolvedValueOnce({
      ok: true,
      json: async () => ({ total: 1, limit: 20, offset: 0, items: [{
        id: 9, body: 'Read the public record\n\nhttps://example.gov/public-record',
        author: { id: 2, display_name: 'Civic neighbor' }, moderation_status: 'published', reply_count: 0,
        created_at: '2026-08-29T00:00:00Z', updated_at: '2026-08-29T00:00:00Z', attachments: [],
        reactions: { like: 0, insightful: 0, disagree: 0 }, viewer_reactions: [], viewer_bookmarked: false,
      }] }),
    } as Response);
    render(<MemoryRouter><DiscussionsPage /></MemoryRouter>);
    const externalLink = await screen.findByRole('link', { name: /https:\/\/example.gov\/public-record/ });
    expect(externalLink.getAttribute('href')).toBe('https://example.gov/public-record');
    expect(externalLink.getAttribute('target')).toBe('_blank');
  });

  it('publishes a Facebook share URL as a discussion link card', async () => {
    authenticated = true;
    vi.mocked(fetch)
      .mockResolvedValueOnce({ ok: true, json: async () => ({ total: 0, limit: 20, offset: 0, items: [] }) } as Response);
    render(<MemoryRouter><DiscussionsPage /></MemoryRouter>);
    const message = await screen.findByLabelText('Create a post');
    vi.mocked(fetch).mockResolvedValueOnce({ ok: true, json: async () => ({
      provider: 'facebook', canonical_url: 'https://www.facebook.com/share/1Dkn9QoujF/',
      suggested_issue: null, alternatives: [], confidence: 'low', metadata_available: false,
    }) } as Response);
    fireEvent.change(message, { target: { value: 'https://www.facebook.com/share/1Dkn9QoujF/?mibextid=wwXIfr' } });
    await waitFor(() => expect(screen.getByText('Facebook posts are published here as link cards.')).toBeTruthy());
    await waitFor(() => expect(screen.getByText('We will post the link as shared.')).toBeTruthy(), { timeout: 2000 });
    vi.mocked(fetch).mockResolvedValueOnce({ ok: true, json: async () => ({ id: 12, moderation_status: 'published', message: 'Posted' }) } as Response);
    vi.mocked(fetch).mockResolvedValueOnce({ ok: true, json: async () => ({ total: 1, limit: 20, offset: 0, items: [{
      id: 12, body: 'Shared a Facebook post.', author: { id: 2, display_name: 'You' }, moderation_status: 'published',
      reply_count: 0, created_at: '2026-12-06T00:00:00Z', updated_at: '2026-12-06T00:00:00Z', attachments: [],
      video_link: { provider: 'facebook', provider_video_id: '1Dkn9QoujF', canonical_url: 'https://www.facebook.com/share/1Dkn9QoujF/' },
      reactions: { like: 0, insightful: 0, disagree: 0 }, viewer_reactions: [], viewer_bookmarked: false,
    }] }) } as Response);
    fireEvent.click(screen.getByRole('button', { name: 'Post' }));
    expect(await screen.findByText('Facebook post shared.')).toBeTruthy();
    expect(screen.getByRole('link', { name: /Open the shared post on Facebook/ }).getAttribute('href')).toBe('https://www.facebook.com/share/1Dkn9QoujF/');
  });

  it('publishes a text-only Reddit URL as a discussion link card', async () => {
    authenticated = true;
    vi.mocked(fetch)
      .mockResolvedValueOnce({ ok: true, json: async () => ({ total: 0, limit: 20, offset: 0, items: [] }) } as Response);
    render(<MemoryRouter><DiscussionsPage /></MemoryRouter>);
    const message = await screen.findByLabelText('Create a post');
    fireEvent.change(message, { target: { value: 'https://www.reddit.com/r/AskFoodHistorians/s/VN3HxogZCy' } });
    await waitFor(() => expect(screen.getByText('Reddit posts are published here as link cards.')).toBeTruthy());
    await waitFor(() => expect(screen.getByText('We will post the link as shared.')).toBeTruthy());
    vi.mocked(fetch).mockResolvedValueOnce({ ok: true, json: async () => ({ id: 13, moderation_status: 'published', message: 'Posted' }) } as Response);
    vi.mocked(fetch).mockResolvedValueOnce({ ok: true, json: async () => ({ total: 1, limit: 20, offset: 0, items: [{
      id: 13, body: 'https://www.reddit.com/r/AskFoodHistorians/s/VN3HxogZCy', author: { id: 2, display_name: 'You' }, moderation_status: 'published',
      reply_count: 0, created_at: '2026-12-06T00:00:00Z', updated_at: '2026-12-06T00:00:00Z', attachments: [],
      reactions: { like: 0, insightful: 0, disagree: 0 }, viewer_reactions: [], viewer_bookmarked: false,
    }] }) } as Response);
    vi.mocked(fetch).mockResolvedValueOnce({ ok: true, json: async () => ({ title: 'A food history question', excerpt: 'First paragraph…' }) } as Response);
    fireEvent.click(screen.getByRole('button', { name: 'Post' }));
    expect(await screen.findByText('Reddit post shared.')).toBeTruthy();
    expect(await screen.findByText('A food history question')).toBeTruthy();
    expect(screen.getByText('First paragraph…')).toBeTruthy();
    expect(screen.getByRole('link', { name: /Open the shared post on Reddit/ }).getAttribute('href')).toBe('https://www.reddit.com/r/AskFoodHistorians/s/VN3HxogZCy');
    const request = vi.mocked(fetch).mock.calls.find(([url, init]) => String(url).endsWith('/discussions') && init?.method === 'POST');
    expect(String(request?.[1]?.body)).toContain('"link_url":"https://www.reddit.com/r/AskFoodHistorians/s/VN3HxogZCy"');
  });

  it('publishes an X status URL as a discussion link card', async () => {
    authenticated = true;
    vi.mocked(fetch)
      .mockResolvedValueOnce({ ok: true, json: async () => ({ total: 0, limit: 20, offset: 0, items: [] }) } as Response);
    render(<MemoryRouter><DiscussionsPage /></MemoryRouter>);
    const message = await screen.findByLabelText('Create a post');
    fireEvent.change(message, { target: { value: 'https://x.com/eventsukraine/status/2129487151561925068?a=NjbehJawp7QLntfdqPs&s=46' } });
    await waitFor(() => expect(screen.getByText('X posts are published here as link cards.')).toBeTruthy());
    await waitFor(() => expect(screen.getByText('We will post the link as shared.')).toBeTruthy());
    vi.mocked(fetch).mockResolvedValueOnce({ ok: true, json: async () => ({ id: 13, moderation_status: 'published', message: 'Posted' }) } as Response);
    vi.mocked(fetch).mockResolvedValueOnce({ ok: true, json: async () => ({ total: 1, limit: 20, offset: 0, items: [{
      id: 13, body: 'https://x.com/eventsukraine/status/2129487151561925068', author: { id: 2, display_name: 'You' }, moderation_status: 'published',
      reply_count: 0, created_at: '2026-12-06T00:00:00Z', updated_at: '2026-12-06T00:00:00Z', attachments: [],
      reactions: { like: 0, insightful: 0, disagree: 0 }, viewer_reactions: [], viewer_bookmarked: false,
    }] }) } as Response);
    fireEvent.click(screen.getByRole('button', { name: 'Post' }));
    expect(await screen.findByText('X post shared.')).toBeTruthy();
    expect(screen.getByRole('link', { name: /Open the shared post on X/ }).getAttribute('href')).toBe('https://x.com/eventsukraine/status/2129487151561925068');
    const request = vi.mocked(fetch).mock.calls.find(([url, init]) => String(url).endsWith('/discussions') && init?.method === 'POST');
    expect(String(request?.[1]?.body)).toContain('"link_url":"https://x.com/eventsukraine/status/2129487151561925068?a=NjbehJawp7QLntfdqPs&s=46"');
  });
});

