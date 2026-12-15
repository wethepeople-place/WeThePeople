import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { fetchPublicDiscussion } from '../api/civic';
import FeedCommentPreview from '../components/FeedCommentPreview';

vi.mock('../api/civic', () => ({ fetchPublicDiscussion: vi.fn(), fetchVideoComments: vi.fn() }));
vi.mock('../api/governmentFeed', () => ({ fetchGovernmentFeedComments: vi.fn() }));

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
    } as Awaited<ReturnType<typeof fetchPublicDiscussion>>);
    const onComments = vi.fn();
    render(<FeedCommentPreview kind="post" id={42} count={300} onComments={onComments} />);

    await waitFor(() => expect(screen.getAllByRole('button', { name: /Member \d/ })).toHaveLength(3));
    expect(observe).not.toHaveBeenCalled();
    expect(fetchPublicDiscussion).toHaveBeenCalledWith(42, true);
    expect(screen.queryByText('Comment 4')).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'View all 300 comments' }));
    expect(onComments).toHaveBeenCalledOnce();
  });

  it('leaves the feed unchanged when there are no comments', () => {
    render(<FeedCommentPreview kind="post" id={42} count={0} onComments={vi.fn()} />);
    expect(screen.queryByLabelText('WeThePeople comment previews')).toBeNull();
    expect(fetchPublicDiscussion).not.toHaveBeenCalled();
  });

  it('reserves the finished preview height while comments load', async () => {
    let resolveComments!: (value: Awaited<ReturnType<typeof fetchPublicDiscussion>>) => void;
    vi.mocked(fetchPublicDiscussion).mockReturnValue(new Promise((resolve) => { resolveComments = resolve; }));

    render(<FeedCommentPreview kind="post" id={42} count={3} onComments={vi.fn()} />);

    const preview = screen.getByLabelText('WeThePeople comment previews');
    expect(preview.style.minHeight).toBe('196px');
    expect(preview.getAttribute('aria-busy')).toBe('true');
    expect(preview.querySelectorAll('[data-comment-preview-placeholder]')).toHaveLength(3);

    await act(async () => resolveComments({
      replies: [1, 2, 3].map((id) => ({ id, body: `Comment ${id}`, author: { display_name: `Member ${id}` } })),
    } as Awaited<ReturnType<typeof fetchPublicDiscussion>>));

    await waitFor(() => expect(preview.getAttribute('aria-busy')).toBe('false'));
    expect(preview.style.minHeight).toBe('196px');
    expect(screen.getAllByRole('button', { name: /Member \d/ })).toHaveLength(3);
  });
});
