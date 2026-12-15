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

  it('updates every card immediately without submitting or reloading the feed', async () => {
    let finishSave: ((value: { following: boolean }) => void) | undefined;
    vi.mocked(getDiscussionUserFollow).mockResolvedValue({ following: false });
    vi.mocked(setDiscussionUserFollow).mockImplementation(() => new Promise((resolve) => { finishSave = resolve; }));
    const submit = vi.fn((event: React.FormEvent) => event.preventDefault());

    render(<MemoryRouter><form onSubmit={submit}>
      <UserFollowButton userId={41} displayName="Stuart Hanz" />
      <UserFollowButton userId={41} displayName="Stuart Hanz" />
    </form></MemoryRouter>);

    const followButtons = await screen.findAllByRole('button', { name: 'Follow Stuart Hanz' });
    await waitFor(() => expect(followButtons.every((button) => !button.hasAttribute('disabled'))).toBe(true));
    fireEvent.click(followButtons[0]);

    const followingButtons = screen.getAllByRole('button', { name: 'Unfollow Stuart Hanz' });
    expect(followingButtons).toHaveLength(2);
    expect(followingButtons.every((button) => button.getAttribute('aria-pressed') === 'true')).toBe(true);
    expect(submit).not.toHaveBeenCalled();
    expect(getDiscussionUserFollow).toHaveBeenCalledTimes(1);

    finishSave?.({ following: true });
    await waitFor(() => expect(followingButtons[0].getAttribute('aria-busy')).toBe('false'));
  });

  it('reuses the loaded state when another card for that user mounts later', async () => {
    vi.mocked(getDiscussionUserFollow).mockResolvedValue({ following: true });
    const first = render(<MemoryRouter><UserFollowButton userId={42} displayName="Civic Neighbor" /></MemoryRouter>);
    await screen.findByRole('button', { name: 'Unfollow Civic Neighbor' });
    first.unmount();

    render(<MemoryRouter><UserFollowButton userId={42} displayName="Civic Neighbor" /></MemoryRouter>);
    const reused = screen.getByRole('button', { name: 'Unfollow Civic Neighbor' });
    expect(reused.hasAttribute('disabled')).toBe(false);
    expect(getDiscussionUserFollow).toHaveBeenCalledTimes(1);
  });

  it('rolls every card back if saving the optimistic follow fails', async () => {
    let rejectSave: ((reason: Error) => void) | undefined;
    vi.mocked(getDiscussionUserFollow).mockResolvedValue({ following: false });
    vi.mocked(setDiscussionUserFollow).mockImplementation(() => new Promise((_, reject) => { rejectSave = reject; }));

    render(<MemoryRouter>
      <UserFollowButton userId={43} displayName="Civic Neighbor" />
      <UserFollowButton userId={43} displayName="Civic Neighbor" />
    </MemoryRouter>);

    const followButtons = await screen.findAllByRole('button', { name: 'Follow Civic Neighbor' });
    await waitFor(() => expect(followButtons.every((button) => !button.hasAttribute('disabled'))).toBe(true));
    fireEvent.click(followButtons[0]);
    expect(screen.getAllByRole('button', { name: 'Unfollow Civic Neighbor' })).toHaveLength(2);

    rejectSave?.(new Error('Network unavailable'));
    await waitFor(() => expect(screen.getAllByRole('button', { name: 'Follow Civic Neighbor' })).toHaveLength(2));
    expect(screen.getByRole('alert').textContent).toContain('Network unavailable');
  });
});

