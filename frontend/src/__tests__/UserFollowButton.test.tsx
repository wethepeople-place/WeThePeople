import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import UserFollowButton from '../components/UserFollowButton';
import { getDiscussionUserFollow, setDiscussionUserFollow } from '../api/civic';

let authenticated = true;
let viewer: { id: number } | null = { id: 7 };

vi.mock('../contexts/AuthContext', () => ({
  useAuth: () => ({ isAuthenticated: authenticated, user: viewer }),
}));
vi.mock('../api/civic', () => ({
  getDiscussionUserFollow: vi.fn(),
  setDiscussionUserFollow: vi.fn(),
}));

describe('UserFollowButton', () => {
  beforeEach(() => {
    authenticated = true;
    viewer = { id: 7 };
    vi.mocked(getDiscussionUserFollow).mockReset();
    vi.mocked(setDiscussionUserFollow).mockReset();
  });

  it('loads and changes the real user follow state', async () => {
    vi.mocked(getDiscussionUserFollow).mockResolvedValue({ following: false });
    vi.mocked(setDiscussionUserFollow)
      .mockResolvedValueOnce({ following: true })
      .mockResolvedValueOnce({ following: false });

    render(<MemoryRouter><UserFollowButton userId={31} displayName="Stuart Hanz" /></MemoryRouter>);

    const follow = await screen.findByRole('button', { name: 'Follow Stuart Hanz' });
    await waitFor(() => expect(follow.hasAttribute('disabled')).toBe(false));
    fireEvent.click(follow);
    const unfollow = await screen.findByRole('button', { name: 'Unfollow Stuart Hanz' });
    expect(unfollow.getAttribute('aria-pressed')).toBe('true');
    fireEvent.click(unfollow);
    await waitFor(() => expect(screen.getByRole('button', { name: 'Follow Stuart Hanz' }).getAttribute('aria-pressed')).toBe('false'));

    expect(getDiscussionUserFollow).toHaveBeenCalledWith(31);
    expect(setDiscussionUserFollow).toHaveBeenNthCalledWith(1, 31, true);
    expect(setDiscussionUserFollow).toHaveBeenNthCalledWith(2, 31, false);
  });

  it('sends signed-out visitors through login and back to the feed', () => {
    authenticated = false;
    viewer = null;
    render(<MemoryRouter><UserFollowButton userId={32} displayName="Civic Neighbor" /></MemoryRouter>);
    const link = screen.getByRole('link', { name: 'Sign in to follow Civic Neighbor' });
    expect(link.getAttribute('href')).toContain('/login?next=');
  });

  it('does not offer following yourself', () => {
    const { container } = render(<MemoryRouter><UserFollowButton userId={7} displayName="Me" /></MemoryRouter>);
    expect(container.textContent).toBe('');
  });
});

