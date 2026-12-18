import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { MemoryRouter } from 'react-router-dom';

import { fetchPublicDiscussion, setDiscussionReplyReaction } from '../api/civic';
import FeedCommentPreview from '../components/FeedCommentPreview';

vi.mock('../api/civic', () => ({
  fetchPublicDiscussion: vi.fn(),
  fetchVideoComments: vi.fn(),
  setDiscussionReaction: vi.fn(),
  setDiscussionReplyReaction: vi.fn(),
}));
vi.mock('../api/governmentFeed', () => ({ fetchGovernmentFeedComments: vi.fn(), setGovernmentFeedCommentReaction: vi.fn() }));
vi.mock('../contexts/AuthContext', () => ({ useAuth: () => ({ authedFetch: vi.fn(), isAuthenticated: true }) }));

const renderPreview = (props: React.ComponentProps<typeof FeedCommentPreview>) => render(<MemoryRouter><FeedCommentPreview {...props} /></MemoryRouter>);

describe('FeedCommentPreview', () => {
  beforeEach(() => vi.clearAllMocks());
  afterEach(() => vi.unstubAllGlobals());

  it('shows at most three WeThePeople comments without waiting for the preview to enter the viewport', async () => {
    const observe = vi.fn();
    vi.stubGlobal('IntersectionObserver', class {
      root = null;
      rootMargin = '0px';
      thresholds = [];
      observe = observe;
      unobserve = vi.fn();
      disconnect = vi.fn();
      takeRecords = () => [];
    });
    vi.mocked(fetchPublicDiscussion).mockResolvedValue({
      replies: [1, 2, 3, 4].map((id) => ({ id, body: `Comment ${id}`, author: { display_name: `Member ${id}` } })),
    } as unknown as Awaited<ReturnType<typeof fetchPublicDiscussion>>);
    const onComments = vi.fn();
    renderPreview({ kind: 'post', id: 42, count: 300, onComments });

    await waitFor(() => expect(screen.getAllByRole('button', { name: /Member \d Comment/ })).toHaveLength(3));
    expect(observe).not.toHaveBeenCalled();
    expect(fetchPublicDiscussion).toHaveBeenCalledWith(42, true);
    expect(screen.queryByText('Comment 4')).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'View all 300 comments' }));
    expect(onComments).toHaveBeenCalledOnce();
  });

  it('uses a full-width touch target to enter the comments view', async () => {
    vi.mocked(fetchPublicDiscussion).mockResolvedValue({
      replies: [{ id: 1, body: 'A useful comment', author: { display_name: 'Member 1' } }],
    } as unknown as Awaited<ReturnType<typeof fetchPublicDiscussion>>);

    renderPreview({ kind: 'post', id: 42, count: 1, onComments: vi.fn() });

    const entry = await screen.findByRole('button', { name: 'Join the conversation' });
    expect(entry.className).toContain('w-full');
    expect(entry.className).toContain('min-h-11');
    expect(entry.className).toContain('justify-center');
  });

  it('leaves the feed unchanged when there are no comments', () => {
    renderPreview({ kind: 'post', id: 42, count: 0, onComments: vi.fn() });
    expect(screen.queryByLabelText('WeThePeople comment previews')).toBeNull();
    expect(fetchPublicDiscussion).not.toHaveBeenCalled();
  });

  it('reserves the finished preview height while comments load', async () => {
    let resolveComments!: (value: Awaited<ReturnType<typeof fetchPublicDiscussion>>) => void;
    vi.mocked(fetchPublicDiscussion).mockReturnValue(new Promise((resolve) => { resolveComments = resolve; }));

    renderPreview({ kind: 'post', id: 42, count: 3, onComments: vi.fn() });

    const preview = screen.getByLabelText('WeThePeople comment previews');
    expect(preview.style.minHeight).toBe('292px');
    expect(preview.getAttribute('aria-busy')).toBe('true');
    expect(preview.querySelectorAll('[data-comment-preview-placeholder]')).toHaveLength(3);

    await act(async () => resolveComments({
      replies: [1, 2, 3].map((id) => ({ id, body: `Comment ${id}`, author: { display_name: `Member ${id}` } })),
    } as Awaited<ReturnType<typeof fetchPublicDiscussion>>));

    await waitFor(() => expect(preview.getAttribute('aria-busy')).toBe('false'));
    expect(preview.style.minHeight).toBe('292px');
    expect(screen.getAllByRole('button', { name: /Member \d Comment/ })).toHaveLength(3);
  });

  it('shows more comment text and expands the rest without opening the comments panel', async () => {
    const body = 'This is a deliberately long feed comment that should show several useful lines before it is shortened, while still letting the reader expand the complete thought directly inside the feed card without losing their place.';
    const onComments = vi.fn();
    vi.mocked(fetchPublicDiscussion).mockResolvedValue({
      replies: [{ id: 8, body, author: { display_name: 'Member 8' }, reactions: {}, viewer_reactions: [] }],
    } as unknown as Awaited<ReturnType<typeof fetchPublicDiscussion>>);

    renderPreview({ kind: 'post', id: 42, count: 1, onComments });

    const viewMore = await screen.findByRole('button', { name: 'View more' });
    expect(screen.getByText(body).parentElement?.className).toContain('line-clamp-3');
    fireEvent.click(viewMore);
    expect(screen.getByRole('button', { name: 'Show less' }).getAttribute('aria-expanded')).toBe('true');
    expect(screen.getByText(body).parentElement?.className).not.toContain('line-clamp-3');
    expect(onComments).not.toHaveBeenCalled();
  });

  it('offers direct love and dislike actions on each feed comment', async () => {
    vi.mocked(fetchPublicDiscussion).mockResolvedValue({
      replies: [{ id: 7, body: 'Rent is through the roof', author: { display_name: 'Member 7' }, reactions: { like: 0, insightful: 0, disagree: 0 }, viewer_reactions: [], viewer_bookmarked: false }],
    } as unknown as Awaited<ReturnType<typeof fetchPublicDiscussion>>);
    vi.mocked(setDiscussionReplyReaction).mockResolvedValue({ reaction: 'like', enabled: true, reactions: { like: 1, insightful: 0, disagree: 0 } });

    renderPreview({ kind: 'post', id: 42, count: 1, onComments: vi.fn() });

    const love = await screen.findByRole('button', { name: 'Love comment by Member 7, 0' });
    expect(love.textContent).toBe('0');
    expect(screen.getByRole('button', { name: 'Dislike comment by Member 7, 0' })).toBeTruthy();
    fireEvent.click(love);

    await waitFor(() => expect(setDiscussionReplyReaction).toHaveBeenCalledWith(7, 'like', true));
    const loved = await screen.findByRole('button', { name: 'Love comment by Member 7, 1' });
    expect(loved.getAttribute('aria-pressed')).toBe('true');
    expect(loved.textContent).toBe('1');
  });
});



