import { render, screen, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import FeedActionBar from '../components/FeedActionBar';

const actions = {
  onLike: vi.fn(),
  onDislike: vi.fn(),
  onComments: vi.fn(),
  onSave: vi.fn(),
};

describe('FeedActionBar', () => {
  it('keeps every labeled post action together on the left', () => {
    render(<FeedActionBar contentType="post" likeCount={4} dislikeCount={2} commentCount={3} liked={false} disliked={false} saved={false} {...actions} shareUrl="https://app.wethepeople.place/videos?post=7" shareTitle="Community post" shareText="Community post" />);

    const bar = screen.getByLabelText('Post actions');
    expect(bar.className).toContain('justify-start');
    expect(bar.className).not.toContain('justify-end');
    expect(within(bar).getByRole('button', { name: 'Like post, 4 likes' }).textContent).toContain('Like');
    expect(within(bar).getByRole('button', { name: 'Dislike post, 2 dislikes' }).textContent).toContain('Dislike');
    expect(within(bar).getByRole('button', { name: 'Comments, 3' }).textContent).toContain('Comments');
    expect(within(bar).getByRole('button', { name: 'Save post' }).textContent).toContain('Save');
    expect(within(bar).getByRole('button', { name: 'Share this post' }).textContent).toContain('Share');
  });

  it('uses the same left-aligned controls for video cards', () => {
    render(<FeedActionBar contentType="video" likeCount={8} dislikeCount={1} commentCount={5} liked disliked saved {...actions} shareUrl="https://app.wethepeople.place/videos/community-42" shareTitle="Civic video" shareText="Civic video" />);

    const bar = screen.getByLabelText('Video actions');
    expect(bar.className).toContain('justify-start');
    expect(within(bar).getByRole('button', { name: 'Unlike video, 8 likes' }).textContent).toContain('Like');
    expect(within(bar).getByRole('button', { name: 'Remove dislike from video, 1 dislikes' }).textContent).toContain('Dislike');
    expect(within(bar).getByRole('button', { name: 'Remove video from saved' }).textContent).toContain('Saved');
  });
});
