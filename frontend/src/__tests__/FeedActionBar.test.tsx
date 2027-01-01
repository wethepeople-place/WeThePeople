import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import FeedActionBar from '../components/FeedActionBar';

const actions = {
  onLike: vi.fn(),
  onDislike: vi.fn(),
  onComments: vi.fn(),
  onSave: vi.fn(),
};

describe('FeedActionBar', () => {
  afterEach(() => vi.unstubAllGlobals());

  it.each(['post', 'video'] as const)('copies just the %s caption before opening Windows Share', async (contentType) => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    const share = vi.fn().mockRejectedValue(new DOMException('Cancelled', 'AbortError'));
    vi.stubGlobal('navigator', { userAgent: 'Mozilla/5.0 (Windows NT 10.0)', clipboard: { writeText }, share });
    const url = 'https://politicsgram.com/' + (contentType === 'video' ? 'watch/community-1485' : 'discuss/1479');
    const text = 'Full caption\nhttps://x.com/example/status/123456';
    render(<FeedActionBar contentType={contentType} likeCount={0} dislikeCount={0} commentCount={0} liked={false} disliked={false} saved={false} {...actions} shareUrl={url} shareTitle="Headline" shareText={text} />);
    fireEvent.click(screen.getByRole('button', { name: 'Share this ' + contentType }));
    await waitFor(() => expect(share).toHaveBeenCalledWith({ title: 'Headline', text, url }));
    expect(writeText).toHaveBeenCalledExactlyOnceWith('Full caption');
    expect(writeText.mock.invocationCallOrder[0]).toBeLessThan(share.mock.invocationCallOrder[0]);
  });

  it('still opens Windows Share when clipboard access fails', async () => {
    const share = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal('navigator', { userAgent: 'Windows', clipboard: { writeText: vi.fn().mockRejectedValue(new Error('Denied')) }, share });
    render(<FeedActionBar contentType="post" likeCount={0} dislikeCount={0} commentCount={0} liked={false} disliked={false} saved={false} {...actions} shareUrl="https://politicsgram.com/discuss/1479" shareTitle="Post" shareText="Full caption" />);
    fireEvent.click(screen.getByRole('button', { name: 'Share this post' }));
    await waitFor(() => expect(share).toHaveBeenCalledOnce());
  });

  it.each(['post', 'video', 'official update'] as const)('copies the expected share text for a %s', async (contentType) => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal('navigator', { clipboard: { writeText } });
    const url = 'https://politicsgram.com/' + (contentType === 'video' ? 'watch/community-42' : contentType === 'post' ? 'discuss/42' : 'share/government/event');
    render(<FeedActionBar contentType={contentType} likeCount={0} dislikeCount={0} commentCount={0} liked={false} disliked={false} saved={false} {...actions} shareUrl={url} shareTitle="Short" shareText="Full description" />);
    fireEvent.click(screen.getByRole('button', { name: 'Share this ' + contentType }));
    const official = contentType === 'official update';
    await screen.findByRole('button', { name: official ? 'Link copied' : 'Description and link copied' });
    expect(writeText).toHaveBeenCalledWith(official ? url : 'Full description\n\n' + url);
  });

  it('keeps every post action accessible in a symmetric row', () => {
    render(<FeedActionBar contentType="post" likeCount={4} dislikeCount={2} commentCount={3} liked={false} disliked={false} saved={false} {...actions} shareUrl="https://wethepeople.place/videos?post=7" shareTitle="Community post" shareText="Community post" />);

    const bar = screen.getByLabelText('Post actions');
    expect(bar.className).toContain('grid-cols-5');
    expect(bar.className).toContain('gap-2');
    expect(within(bar).getByRole('button', { name: 'Like post, 4 likes' }).textContent).toContain('Like');
    expect(within(bar).getByRole('button', { name: 'Dislike post, 2 dislikes' }).textContent).toContain('Dislike');
    const comments = within(bar).getByRole('button', { name: 'Comments, 3' });
    expect(comments.textContent).toContain('Comments');
    expect(comments.getAttribute('aria-pressed')).toBe('true');
    expect(comments.className).toContain('bg-[#F5B800]');
    expect(comments.className).toContain('!text-[#080E1A]');
    expect(within(bar).getByRole('button', { name: 'Save post' }).textContent).toContain('Save');
    expect(within(bar).getByRole('button', { name: 'Share this post' }).textContent).toContain('Share');
  });

  it('leaves Comments neutral when no preview is open', () => {
    render(<FeedActionBar contentType="post" likeCount={0} dislikeCount={0} commentCount={0} liked={false} disliked={false} saved={false} {...actions} shareUrl="https://wethepeople.place/videos?post=7" shareTitle="Community post" shareText="Community post" />);

    const comments = screen.getByRole('button', { name: 'Comments, 0' });
    expect(comments.getAttribute('aria-pressed')).toBe('false');
    expect(comments.className).not.toContain('bg-[#F5B800]');
  });

  it('fits all five actions on one mobile row and restores labels on desktop', () => {
    render(<FeedActionBar contentType="post" likeCount={4} dislikeCount={2} commentCount={3} liked={false} disliked={false} saved={false} {...actions} shareUrl="https://wethepeople.place/videos?post=7" shareTitle="Community post" shareText="Community post" />);

    const bar = screen.getByLabelText('Post actions');
    expect(bar.className).toContain('grid');
    expect(bar.className).toContain('grid-cols-5');

    for (const label of ['Like', 'Dislike', 'Comments', 'Save', 'Share']) {
      const text = within(bar).getByText(label);
      expect(text.className).toContain('hidden');
      expect(text.className).toContain('md:inline');
    }

    expect(within(bar).getAllByRole('button')).toHaveLength(5);
    expect(within(bar).getByRole('button', { name: 'Like post, 4 likes' }).className).toContain('w-full');
    expect(within(bar).getByRole('button', { name: 'Share this post' }).className).toContain('w-full');
  });

  it('gives every mobile action a forgiving touch target', () => {
    render(<FeedActionBar contentType="post" likeCount={4} dislikeCount={2} commentCount={3} liked={false} disliked={false} saved={false} {...actions} shareUrl="https://wethepeople.place/videos?post=7" shareTitle="Community post" shareText="Community post" />);

    const bar = screen.getByLabelText('Post actions');
    for (const button of within(bar).getAllByRole('button')) {
      expect(button.className).toContain('min-h-12');
      expect(button.className).toContain('touch-manipulation');
      expect(button.className).toContain('md:min-h-11');
    }

    for (const label of ['Like post, 4 likes', 'Dislike post, 2 dislikes', 'Comments, 3', 'Save post', 'Share this post']) {
      expect(within(bar).getByRole('button', { name: label }).querySelector('svg')?.getAttribute('class')).toContain('h-5');
    }
  });

  it('uses the same symmetric controls for video cards', () => {
    render(<FeedActionBar contentType="video" likeCount={8} dislikeCount={1} commentCount={5} liked disliked saved {...actions} shareUrl="https://wethepeople.place/videos/community-42" shareTitle="Civic video" shareText="Civic video" />);

    const bar = screen.getByLabelText('Video actions');
    expect(bar.className).toContain('grid-cols-5');
    expect(within(bar).getByRole('button', { name: 'Unlike video, 8 likes' }).textContent).toContain('Like');
    expect(within(bar).getByRole('button', { name: 'Remove dislike from video, 1 dislikes' }).textContent).toContain('Dislike');
    expect(within(bar).getByRole('button', { name: 'Remove video from saved' }).textContent).toContain('Saved');
  });
});

