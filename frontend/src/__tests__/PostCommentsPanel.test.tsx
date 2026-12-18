import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, expect, it, vi } from 'vitest';

import { invalidatePublicDiscussion, type PublicDiscussionPost } from '../api/civic';
import PostCommentsPanel from '../components/PostCommentsPanel';

vi.mock('../contexts/AuthContext', () => ({ useAuth: () => ({ isAuthenticated: true }) }));

const post: PublicDiscussionPost = {
  id: 72,
  body: 'A community post',
  author: { id: 3, display_name: 'Resident' },
  moderation_status: 'published',
  reply_count: 0,
  created_at: '2026-12-17T00:00:00Z',
  updated_at: '2026-12-17T00:00:00Z',
  attachments: [],
  video_link: null,
  native_video: null,
  image: null,
  reactions: { like: 0, insightful: 0, disagree: 0 },
  viewer_reactions: [],
  viewer_bookmarked: false,
};

afterEach(() => {
  invalidatePublicDiscussion(post.id);
  vi.unstubAllGlobals();
});

it('updates only the parent post count after submitting a comment', async () => {
  let replied = false;
  const onReply = vi.fn();
  vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    if (init?.method === 'POST' && url.endsWith('/discussions/72/replies')) {
      replied = true;
      return { ok: true, json: async () => ({ id: 91, post_id: 72, moderation_status: 'published' }) };
    }
    if (url.endsWith('/discussions/72')) {
      return {
        ok: true,
        json: async () => ({
          ...post,
          reply_count: replied ? 1 : 0,
          reply_total: replied ? 1 : 0,
          replies: replied ? [{
            id: 91,
            parent_reply_id: null,
            body: 'A focused reply',
            author: { id: 3, display_name: 'Resident' },
            created_at: '2026-12-17T00:01:00Z',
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

  render(<MemoryRouter><PostCommentsPanel post={post} open onClose={vi.fn()} onReply={onReply} /></MemoryRouter>);

  const composer = await screen.findByRole('textbox', { name: 'Add a comment' });
  expect(composer.getAttribute('rows')).toBe('1');
  expect(composer.className).toContain('h-12');
  expect(composer.className).toContain('bg-[var(--color-bg)]');
  expect(screen.getByLabelText('Add image').className).toContain('h-12');
  expect(screen.getByRole('button', { name: 'Post comment' }).className).toContain('w-12');

  fireEvent.change(composer, { target: { value: 'A focused reply' } });
  fireEvent.click(screen.getByRole('button', { name: 'Post comment' }));

  expect(await screen.findByText('A focused reply')).toBeTruthy();
  await waitFor(() => expect(onReply).toHaveBeenCalledWith(1));
  expect(vi.mocked(fetch).mock.calls.filter(([, init]) => !init?.method || init.method === 'GET')).toHaveLength(2);
});
