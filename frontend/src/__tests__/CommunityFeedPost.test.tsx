import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';

import type { PublicDiscussionPost } from '../api/civic';
import CommunityFeedPost from '../components/CommunityFeedPost';

vi.mock('../contexts/AuthContext', () => ({
  useAuth: () => ({ isAuthenticated: false }),
}));

const item: PublicDiscussionPost = {
  id: 42,
  body: 'Protect Social Security.',
  author: { id: 3, display_name: 'Civic Neighbor' },
  moderation_status: 'published',
  reply_count: 0,
  created_at: '2026-12-13T12:00:00Z',
  updated_at: '2026-12-13T12:00:00Z',
  attachments: [{ type: 'issue', reference_id: 'social-security', label: 'Social Security' }],
  video_link: null,
  reactions: { like: 0, insightful: 0, disagree: 0 },
  viewer_reactions: [],
  viewer_bookmarked: false,
};

describe('CommunityFeedPost', () => {
  it('opens the topic ACT page from the third issue action card', () => {
    render(<MemoryRouter><CommunityFeedPost item={item} topics={[{ slug: 'social-security', title: 'Social Security' }]} onChange={vi.fn()} onDeleted={vi.fn()} onComments={vi.fn()} /></MemoryRouter>);

    expect(screen.getByRole('link', { name: 'Act on Social Security' }).getAttribute('href')).toBe('/act?target_type=issue&target_id=social-security');
    expect(screen.queryByRole('link', { name: 'Forecast Social Security' })).toBeNull();
  });
});
