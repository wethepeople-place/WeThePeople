import { useState } from 'react';
import FeedCommentPreview from '../components/FeedCommentPreview';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, expect, it, vi } from 'vitest';

import {
  fetchPublicDiscussion,
  invalidatePublicDiscussion,
  invalidateVideoComments,
} from '../api/civic';
import VideoCommentsPanel from '../components/VideoCommentsPanel';

vi.mock('../contexts/AuthContext', () => ({ useAuth: () => ({ isAuthenticated: true }) }));

const post = (id: number, body = 'Housing video') => ({
  id,
  body,
  author: { id: 3, display_name: 'Resident' },
  moderation_status: 'published',
  reply_count: 0,
  created_at: '2026-12-04T00:00:00Z',
  updated_at: '2026-12-04T00:00:00Z',
  attachments: [],
  video_link: null,
  native_video: null,
  image: null,
  reactions: { like: 0, insightful: 0, disagree: 0 },
  viewer_reactions: [],
  viewer_bookmarked: false,
});

afterEach(() => {
  for (const id of [42, 43, 44, 45]) {
    invalidatePublicDiscussion(id);
    invalidateVideoComments(`community-${id}`);
    invalidateVideoComments(`reviewed-${id}`);
  }
  vi.unstubAllGlobals();
});

it('loads a community video in one request and keeps a posted comment in the open panel', async () => {
  const onClose = vi.fn();
  const onCommentPosted = vi.fn();
  let posted = false;
  const item = post(42);
  vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    if (init?.method === 'POST' && url.includes('/discussions/videos/community-42/comments')) {
      posted = true;
      return { ok: true, json: async () => ({ id: 14, moderation_status: 'published', message: 'Posted' }) };
    }
    if (url.endsWith('/discussions/42')) {
      return {
        ok: true,
        json: async () => ({
          ...item,
          reply_count: posted ? 1 : 0,
          reply_total: posted ? 1 : 0,
          replies: posted ? [{
            id: 14,
            parent_reply_id: null,
            body: 'A useful reply.',
            author: { id: 3, display_name: 'Resident' },
            moderation_status: 'published',
            created_at: '2026-12-04T00:00:01Z',
            updated_at: '2026-12-04T00:00:01Z',
            image: null,
            reactions: { like: 0, insightful: 0, disagree: 0 },
            viewer_reactions: [],
            viewer_bookmarked: false,
          }] : [],
        }),
      };
    }
    throw new Error(`Unexpected request: ${url}`);
  }));

  const { container } = render(<MemoryRouter><VideoCommentsPanel videoId="community-42" videoCaption="Housing video" open onClose={onClose} onCommentPosted={onCommentPosted} /></MemoryRouter>);

  expect(container.firstElementChild?.className).toContain('z-[90]');
  const comment = await screen.findByRole('textbox', { name: 'Add a comment' });
  await waitFor(() => {
    const gets = vi.mocked(fetch).mock.calls.filter(([, init]) => !init?.method || init.method === 'GET');
    expect(gets).toHaveLength(1);
    expect(String(gets[0][0])).toContain('/discussions/42');
    expect(String(gets[0][0])).not.toContain('/discussions/videos/');
  });

  fireEvent.change(comment, { target: { value: 'A useful reply.' } });
  fireEvent.click(screen.getByRole('button', { name: 'Post comment' }));

  expect(await screen.findByText('A useful reply.')).toBeTruthy();
  expect(onCommentPosted).toHaveBeenCalledOnce();
  expect(onClose).not.toHaveBeenCalled();
  const dialog = screen.getByRole('dialog', { name: 'Comments for Housing video' });
  await waitFor(() => expect(dialog.textContent).toContain('Comments 1'));
  expect((comment as HTMLTextAreaElement).value).toBe('');
  expect(comment.getAttribute('rows')).toBe('1');
  expect(comment.className).toContain('h-12');
  expect(comment.className).toContain('bg-[var(--color-bg)]');
  expect(screen.getAllByLabelText('Add image')[0].className).toContain('h-12');
  expect(screen.getByRole('button', { name: 'Post comment' }).className).toContain('h-12');
  expect(vi.mocked(fetch).mock.calls.some(([, init]) => init?.method === 'POST')).toBe(true);
  const gets = vi.mocked(fetch).mock.calls.filter(([, init]) => !init?.method || init.method === 'GET');
  expect(gets).toHaveLength(2);
  gets.forEach(([, init]) => expect(init).toMatchObject({ cache: 'no-store' }));
});

it('refreshes a community thread once after a reply is posted', async () => {
  const onClose = vi.fn();
  let replied = false;
  const item = post(43, 'Original comment');
  vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    if (init?.method === 'POST' && url.endsWith('/discussions/43/replies')) {
      replied = true;
      return { ok: true, json: async () => ({ id: 8, post_id: 43, moderation_status: 'published' }) };
    }
    if (url.endsWith('/discussions/43')) {
      return {
        ok: true,
        json: async () => ({
          ...item,
          reply_count: replied ? 1 : 0,
          reply_total: replied ? 1 : 0,
          replies: replied ? [{
            id: 8,
            parent_reply_id: null,
            body: 'New reply',
            author: { id: 2, display_name: 'Bob' },
            moderation_status: 'published',
            created_at: '2026-11-11T00:01:00Z',
            updated_at: '2026-11-11T00:01:00Z',
            image: null,
            reactions: { like: 0, insightful: 0, disagree: 0 },
            viewer_reactions: [],
            viewer_bookmarked: false,
          }] : [],
        }),
      };
    }
    throw new Error(`Unexpected request: ${url}`);
  }));

  render(<MemoryRouter><VideoCommentsPanel videoId="community-43" videoCaption="Housing video" open onClose={onClose} /></MemoryRouter>);

  const reply = await screen.findByRole('textbox', { name: 'Reply to Resident' });
  fireEvent.change(reply, { target: { value: 'New reply' } });
  fireEvent.click(screen.getByRole('button', { name: 'Post reply' }));

  expect(await screen.findByText('New reply')).toBeTruthy();
  expect(screen.getByText('Bob').className).toContain('text-[var(--color-accent-text)]');
  expect(screen.getByText('New reply').parentElement?.className).toContain('bg-[var(--color-surface-2)]');
  expect(onClose).not.toHaveBeenCalled();
  expect(screen.getByRole('dialog', { name: 'Comments for Housing video' })).toBeTruthy();
  expect(vi.mocked(fetch).mock.calls.filter(([, init]) => !init?.method || init.method === 'GET')).toHaveLength(2);
});

it('reserves header space for the dialog close button when embedded', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValueOnce({ ok: true, json: async () => ({ total: 0, limit: 20, offset: 0, items: [] }) }));

  const { container } = render(<MemoryRouter><VideoCommentsPanel embedded videoId="reviewed-44" videoCaption="Housing video" open onClose={vi.fn()} /></MemoryRouter>);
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

  render(<MemoryRouter><VideoCommentsPanel fullScreenOnMobile videoId="reviewed-45" videoCaption="Housing video" open onClose={vi.fn()} /></MemoryRouter>);
  await screen.findByText('No comments yet');

  const dialog = screen.getByRole('dialog', { name: 'Comments for Housing video' });
  expect(dialog.className).toContain('h-[100dvh]');
  expect(dialog.className).toContain('rounded-none');
  expect(dialog.className).not.toContain('h-[86vh]');
  expect(screen.getByRole('button', { name: 'Close comments' })).toBeTruthy();
});

it('shows the first video comment in the feed after closing the panel without reloading', async () => {
  const videoId = 'reviewed-44';
  let posted = false;
  vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    if (!String(input).includes('/discussions/videos/reviewed-44')) throw new Error(String(input));
    if (init?.method === 'POST') {
      posted = true;
      return { ok: true, json: async () => ({ id: 44, moderation_status: 'published' }) };
    }
    return { ok: true, json: async () => ({ total: posted ? 1 : 0, items: posted ? [post(44, 'New comment')] : [] }) };
  }));

  function Feed() {
    const [count, setCount] = useState(0);
    const [open, setOpen] = useState(true);
    return <>
      <FeedCommentPreview kind="video" id={videoId} count={count} onComments={() => setOpen(true)} />
      {open && <VideoCommentsPanel videoId={videoId} videoCaption="Housing" open onClose={() => setOpen(false)}
        onCommentPosted={() => setCount((current) => current + 1)} />}
    </>;
  }

  render(<MemoryRouter><Feed /></MemoryRouter>);
  await screen.findByText('No comments yet');
  fireEvent.change(screen.getByRole('textbox', { name: 'Add a comment' }), { target: { value: 'New comment' } });
  fireEvent.click(screen.getByRole('button', { name: 'Post comment' }));
  await screen.findByRole('button', { name: /Resident New comment/ });
  fireEvent.keyDown(window, { key: 'Escape' });
  expect(screen.queryByRole('dialog')).toBeNull();
  expect(screen.getByText('New comment')).toBeTruthy();
});

it('previews the newest three community replies without changing the open thread order', async () => {
  const replies = [1, 2, 3, 4].map((id) => ({ id, body: 'Reply ' + id }));
  vi.stubGlobal('fetch', vi.fn(async () => ({
    ok: true, json: async () => ({ ...post(42), reply_total: 4, replies }),
  })));

  const thread = await fetchPublicDiscussion(42);
  const preview = await fetchPublicDiscussion(42, true);
  expect(preview.replies.map((reply) => reply.id)).toEqual([4, 3, 2]);
  expect(thread.replies.map((reply) => reply.id)).toEqual([1, 2, 3, 4]);
  expect(fetch).toHaveBeenCalledOnce();
});
