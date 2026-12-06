
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, expect, it, vi } from 'vitest';

import VideoCommentsPanel from '../components/VideoCommentsPanel';

vi.mock('../contexts/AuthContext', () => ({ useAuth: () => ({ isAuthenticated: true }) }));

afterEach(() => vi.unstubAllGlobals());

it('shows a posted video comment immediately and keeps the panel open', async () => {
  const onClose = vi.fn();
  let posted = false;
  const post = { id: 7, body: 'Housing video', author: { id: 3, display_name: 'Resident' }, moderation_status: 'published', reply_count: 0, created_at: '2026-12-04T00:00:00Z', updated_at: '2026-12-04T00:00:00Z', attachments: [], video_link: null, image: null, reactions: { like: 0, insightful: 0, disagree: 0 }, viewer_reactions: [], viewer_bookmarked: false };
  vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    if (init?.method === 'POST' && url.includes('/discussions/videos/community-42/comments')) {
      posted = true;
      return { ok: true, json: async () => ({ id: 14, moderation_status: 'published', message: 'Posted' }) };
    }
    if (url.endsWith('/discussions/7')) return { ok: true, json: async () => ({ ...post, reply_count: posted ? 1 : 0, reply_total: posted ? 1 : 0, replies: posted ? [{ id: 14, parent_reply_id: null, body: 'A useful reply.', author: { id: 3, display_name: 'Resident' }, moderation_status: 'published', created_at: '2026-12-04T00:00:01Z', updated_at: '2026-12-04T00:00:01Z', image: null }] : [] }) };
    return { ok: true, json: async () => ({ total: 1, limit: 20, offset: 0, items: [{ ...post, reply_count: posted ? 1 : 0 }] }) };
  }));

  const { container } = render(<MemoryRouter><VideoCommentsPanel videoId="community-42" videoCaption="Housing video" open onClose={onClose} /></MemoryRouter>);

  expect(container.firstElementChild?.className).toContain('z-[90]');

  const comment = await screen.findByRole('textbox', { name: 'Add a comment' });
  expect(comment.closest('form')?.className).toContain('items-center');
  fireEvent.change(comment, { target: { value: 'A useful reply.' } });
  fireEvent.click(screen.getByRole('button', { name: 'Post comment' }));

  expect(await screen.findByText('A useful reply.')).toBeTruthy();
  expect(onClose).not.toHaveBeenCalled();
  const dialog = screen.getByRole('dialog', { name: 'Comments for Housing video' });
  await waitFor(() => expect(dialog.textContent).toContain('Comments 1'));
  expect((comment as HTMLTextAreaElement).value).toBe('');
  expect(screen.getAllByLabelText('Add image')[0].className).toContain('h-12');
  expect(screen.getByRole('button', { name: 'Post comment' }).className).toContain('h-12');
  expect(vi.mocked(fetch).mock.calls.some(([, init]) => init?.method === 'POST')).toBe(true);
  vi.mocked(fetch).mock.calls.filter(([, init]) => !init?.method || init.method === 'GET').forEach(([, init]) => expect(init).toMatchObject({ cache: 'no-store' }));
});

it('keeps the panel open and refreshes the thread after a reply is posted', async () => {
  const onClose = vi.fn();
  const post = {
    id: 7,
    body: 'Original comment',
    author: { id: 1, display_name: 'Alice' },
    moderation_status: 'published',
    reply_count: 0,
    created_at: '2026-11-11T00:00:00Z',
    updated_at: '2026-11-11T00:00:00Z',
    attachments: [],
    reactions: { like: 0, insightful: 0, disagree: 0 },
    viewer_reactions: [],
    viewer_bookmarked: false,
  };
  vi.stubGlobal('fetch', vi.fn()
    .mockResolvedValueOnce({ ok: true, json: async () => ({ total: 1, limit: 20, offset: 0, items: [post] }) })
    .mockResolvedValueOnce({ ok: true, json: async () => ({ ...post, reply_total: 0, replies: [] }) })
    .mockResolvedValueOnce({ ok: true, json: async () => ({ id: 8, post_id: 7, moderation_status: 'published' }) })
    .mockResolvedValueOnce({ ok: true, json: async () => ({ ...post, reply_count: 1, reply_total: 1, replies: [{ id: 8, parent_reply_id: null, body: 'New reply', author: { id: 2, display_name: 'Bob' }, created_at: '2026-11-11T00:01:00Z' }] }) })
    .mockResolvedValueOnce({ ok: true, json: async () => ({ total: 1, limit: 20, offset: 0, items: [{ ...post, reply_count: 1 }] }) }));

  render(<MemoryRouter><VideoCommentsPanel videoId="community-42" videoCaption="Housing video" open onClose={onClose} /></MemoryRouter>);

  const reply = await screen.findByRole('textbox', { name: 'Reply to Alice' });
  fireEvent.change(reply, { target: { value: 'New reply' } });
  fireEvent.click(screen.getByRole('button', { name: 'Post reply' }));

  expect(await screen.findByText('New reply')).toBeTruthy();
  expect(onClose).not.toHaveBeenCalled();
  expect(screen.getByRole('dialog', { name: 'Comments for Housing video' })).toBeTruthy();
  expect(vi.mocked(fetch).mock.calls[2][1]).toMatchObject({ method: 'POST' });
});

it('reserves header space for the dialog close button when embedded', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValueOnce({ ok: true, json: async () => ({ total: 0, limit: 20, offset: 0, items: [] }) }));

  const { container } = render(<MemoryRouter><VideoCommentsPanel embedded videoId="community-42" videoCaption="Housing video" open onClose={vi.fn()} /></MemoryRouter>);
  await screen.findByText('No comments yet');

  const panel = container.querySelector('aside');
  expect(panel?.classList.contains('min-h-0')).toBe(true);
  expect(container.querySelector('header')?.classList.contains('md:pr-20')).toBe(true);
  const thread = screen.getByLabelText('Comment thread');
  expect(thread.classList.contains('min-h-0')).toBe(true);
  expect(thread.classList.contains('overflow-y-auto')).toBe(true);
  expect(container.querySelector('footer')?.classList.contains('shrink-0')).toBe(true);
  expect(screen.queryByRole('button', { name: 'Close comments' })).toBeNull();
});

it('uses the full mobile viewport when requested', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValueOnce({ ok: true, json: async () => ({ total: 0, limit: 20, offset: 0, items: [] }) }));

  render(<MemoryRouter><VideoCommentsPanel fullScreenOnMobile videoId="community-42" videoCaption="Housing video" open onClose={vi.fn()} /></MemoryRouter>);
  await screen.findByText('No comments yet');

  const dialog = screen.getByRole('dialog', { name: 'Comments for Housing video' });
  expect(dialog.className).toContain('h-[100dvh]');
  expect(dialog.className).toContain('rounded-none');
  expect(dialog.className).not.toContain('h-[86vh]');
  expect(screen.getByRole('button', { name: 'Close comments' })).toBeTruthy();
});
