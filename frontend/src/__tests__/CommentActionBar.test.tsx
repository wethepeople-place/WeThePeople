import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, expect, it, vi } from 'vitest';

import CommentActionBar from '../components/CommentActionBar';

vi.mock('../contexts/AuthContext', () => ({ useAuth: () => ({ isAuthenticated: true }) }));

afterEach(() => vi.unstubAllGlobals());

it('shows all six compact comment actions and runs love, repost, and copy', async () => {
  const onLove = vi.fn(async () => undefined);
  const onDislike = vi.fn(async () => undefined);
  const onSave = vi.fn(async () => undefined);
  const onRepost = vi.fn(async () => undefined);
  const writeText = vi.fn(async () => undefined);
  Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { writeText } });

  render(<MemoryRouter><CommentActionBar
    authorName="Alice"
    body="Rent is through the roof"
    shareUrl="https://wethepeople.place/?post=7&comment=8"
    loveCount={2}
    dislikeCount={1}
    loved={false}
    disliked={false}
    saved={false}
    onLove={onLove}
    onDislike={onDislike}
    onSave={onSave}
    onRepost={onRepost}
  /></MemoryRouter>);

  expect(screen.getByLabelText("Actions for Alice's comment").className).toContain('grid-cols-6');
  expect(screen.getByRole('button', { name: 'Love comment, 2' })).toBeTruthy();
  expect(screen.getByRole('button', { name: 'Dislike comment, 1' })).toBeTruthy();
  expect(screen.getByRole('button', { name: 'Save comment' })).toBeTruthy();
  expect(screen.getByRole('button', { name: 'Share comment' })).toBeTruthy();
  expect(screen.getByRole('button', { name: 'Repost comment' })).toBeTruthy();
  expect(screen.getByRole('button', { name: 'Copy comment' })).toBeTruthy();

  fireEvent.click(screen.getByRole('button', { name: 'Love comment, 2' }));
  await waitFor(() => expect(onLove).toHaveBeenCalledWith(true));
  fireEvent.click(screen.getByRole('button', { name: 'Repost comment' }));
  await screen.findByText('Comment reposted');
  fireEvent.click(screen.getByRole('button', { name: 'Copy comment' }));
  await screen.findByText('Comment copied');
  expect(writeText).toHaveBeenCalledWith('Rent is through the roof');
});

