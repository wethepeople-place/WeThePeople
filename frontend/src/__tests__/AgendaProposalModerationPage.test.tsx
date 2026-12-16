import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import AgendaProposalModerationPage from '../pages/AgendaProposalModerationPage';

const mocks = vi.hoisted(() => ({
  fetchQueue: vi.fn(),
  review: vi.fn(),
}));

vi.mock('../contexts/AuthContext', () => ({
  useAuth: () => ({
    user: { id: 1, email: 'admin@example.test', display_name: 'Admin', role: 'admin' },
    loading: false,
  }),
}));

vi.mock('../api/civic', () => ({
  fetchAgendaProposalReviewQueue: mocks.fetchQueue,
  reviewAgendaProposal: mocks.review,
}));

const proposal = {
  id: 1,
  slug: 'food-quality',
  title: 'Food Quality',
  summary: 'Food safety, nutrition, labeling, and production standards.',
  status: 'proposed',
  support_count: 1,
  viewer_supports: false,
  author: { id: 7, display_name: 'ilusha42' },
  source_post: { id: 839, body: 'Shared a Facebook video.', created_at: '2026-12-16T13:15:12Z' },
  approved_issue_slug: null,
  duplicate_of_id: null,
  review_note: null,
  reviewed_by_user_id: null,
  reviewed_at: null,
  created_at: '2026-12-16T13:15:13Z',
  updated_at: '2026-12-16T13:15:13Z',
};

describe('AgendaProposalModerationPage', () => {
  beforeEach(() => {
    mocks.fetchQueue.mockReset();
    mocks.review.mockReset();
    mocks.fetchQueue.mockResolvedValue({
      items: [proposal],
      merge_targets: [{ slug: 'food-and-agriculture', title: 'Food & Agriculture' }],
    });
  });

  it('approves a proposed agenda with an auditable review note', async () => {
    mocks.review.mockResolvedValue({
      ...proposal,
      status: 'approved',
      approved_issue_slug: 'food-quality',
      review_note: 'Distinct civic topic.',
      reviewed_by_user_id: 1,
      reviewed_at: '2026-12-16T14:00:00Z',
    });

    render(<MemoryRouter><AgendaProposalModerationPage /></MemoryRouter>);

    await screen.findByRole('heading', { name: 'Food Quality' });
    fireEvent.change(screen.getByLabelText('Review note'), { target: { value: 'Distinct civic topic.' } });
    fireEvent.click(screen.getByRole('button', { name: 'Approve as new agenda' }));

    await waitFor(() => expect(mocks.review).toHaveBeenCalledWith('food-quality', {
      decision: 'approved',
      review_note: 'Distinct civic topic.',
    }));
    expect(await screen.findByText(/Food Quality was approved/i)).toBeTruthy();
    expect(screen.queryByRole('heading', { name: 'Food Quality' })).toBeNull();
  });

  it('requires a destination before merging', async () => {
    render(<MemoryRouter><AgendaProposalModerationPage /></MemoryRouter>);

    await screen.findByRole('heading', { name: 'Food Quality' });
    fireEvent.change(screen.getByLabelText('Review note'), { target: { value: 'Already covered elsewhere.' } });
    fireEvent.click(screen.getByRole('button', { name: 'Merge' }));

    expect(await screen.findByText('Choose the existing agenda that should receive this proposal.')).toBeTruthy();
    expect(mocks.review).not.toHaveBeenCalled();
  });
});
