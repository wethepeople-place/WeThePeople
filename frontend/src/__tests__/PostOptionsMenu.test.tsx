import { afterEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';

import PostOptionsMenu from '../components/PostOptionsMenu';

vi.mock('../contexts/AuthContext', () => ({ useAuth: () => ({ isAuthenticated: true }) }));

const updatedPost = {
  id: 42,
  body: 'Updated civic take',
  author: { id: 7, display_name: 'Community member' },
  moderation_status: 'published' as const,
  reply_count: 0,
  created_at: '2026-12-03T00:00:00Z',
  updated_at: '2026-12-04T00:00:00Z',
  attachments: [{ type: 'issue' as const, reference_id: 'immigration', label: 'Immigration' }],
  video_link: { provider: 'tiktok' as const, provider_video_id: '7679228789091519757', canonical_url: 'https://www.tiktok.com/@source/video/7679228789091519757' },
  reactions: { like: 0, insightful: 0, disagree: 0 },
  viewer_reactions: [],
  viewer_bookmarked: false,
  viewer_is_author: true,
};

describe('PostOptionsMenu', () => {
  afterEach(() => { vi.restoreAllMocks(); vi.unstubAllGlobals(); });

  it('copies the full description and a single PoliticsGram link or the link alone', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal('navigator', { clipboard: { writeText } });
    const description = 'The post compares a $3.50 Magic Kingdom ticket from 1971 with a $189 one-day Disney World ticket for 2026.';
    const url = 'https://politicsgram.com/discuss/1479';
    render(<MemoryRouter><PostOptionsMenu postId={1479} body={description + '\nhttps://x.com/user/status/12345'} topics={[]} shareUrl={url} isOwner={false} onChanged={vi.fn()} onDeleted={vi.fn()} /></MemoryRouter>);
    fireEvent.click(screen.getByRole('button', { name: 'Post options' }));
    fireEvent.click(screen.getByRole('button', { name: 'Copy description and link' }));
    expect((await screen.findByRole('status')).textContent).toContain('Description and link copied');
    expect(writeText).toHaveBeenCalledWith(description + '\n\n' + url);
    fireEvent.click(screen.getByRole('button', { name: 'Post options' }));
    fireEvent.click(screen.getByRole('button', { name: 'Copy post link' }));
    await screen.findByText('Post link copied.');
    expect(writeText).toHaveBeenLastCalledWith(url);
  });

  it('lets the author edit text and topic while keeping media outside the edit payload', async () => {
    const onChanged = vi.fn();
    const fetchMock = vi.fn(async (_input: RequestInfo | URL, init?: RequestInit) => ({ ok: true, json: async () => updatedPost, init }) as unknown as Response);
    vi.stubGlobal('fetch', fetchMock);
    render(<MemoryRouter><PostOptionsMenu postId={42} body="Original civic take" currentTopic={{ slug: 'housing-rent', title: 'Housing & Rent' }} topics={[{ slug: 'housing-rent', title: 'Housing & Rent' }, { slug: 'immigration', title: 'Immigration' }]} shareUrl="https://wethepeople.place/videos/community-42" isOwner hasMedia onChanged={onChanged} onDeleted={vi.fn()} /></MemoryRouter>);

    fireEvent.click(screen.getByRole('button', { name: 'Post options' }));
    expect(screen.getByRole('button', { name: 'Edit post' })).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Delete post' })).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Copy post link' })).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Edit post' }));
    fireEvent.change(screen.getByRole('textbox', { name: 'Post text' }), { target: { value: 'Updated civic take' } });
    fireEvent.change(screen.getByRole('combobox', { name: 'Topic' }), { target: { value: 'immigration' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save changes' }));

    await waitFor(() => expect(onChanged).toHaveBeenCalledWith(updatedPost));
    const [, init] = fetchMock.mock.calls[0];
    expect(init?.method).toBe('PATCH');
    expect(JSON.parse(String(init?.body))).toEqual({ body: 'Updated civic take', issue_slug: 'immigration' });
    expect(String(init?.body)).not.toContain('video_url');
  });

  it('asks for confirmation before deleting the author post', async () => {
    const onDeleted = vi.fn();
    vi.stubGlobal('fetch', vi.fn(async () => ({ ok: true, json: async () => ({ status: 'deleted' }) }) as Response));
    render(<MemoryRouter><PostOptionsMenu postId={42} body="Original civic take" currentTopic={null} topics={[]} shareUrl="https://wethepeople.place/videos?post=42" isOwner onChanged={vi.fn()} onDeleted={onDeleted} /></MemoryRouter>);
    fireEvent.click(screen.getByRole('button', { name: 'Post options' }));
    fireEvent.click(screen.getByRole('button', { name: 'Delete post' }));
    expect(screen.getByRole('dialog', { name: 'Delete post' })).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Delete post' }));
    await waitFor(() => expect(onDeleted).toHaveBeenCalledOnce());
  });
});

