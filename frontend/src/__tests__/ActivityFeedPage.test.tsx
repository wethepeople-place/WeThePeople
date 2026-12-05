import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';

import { apiClient } from '../api/client';
import ActivityFeedPage from '../pages/ActivityFeedPage';

vi.mock('../components/SectorHeader', () => ({ PoliticsSectorHeader: () => null }));
vi.mock('../api/client', () => ({
  apiClient: {
    getRecentActions: vi.fn().mockResolvedValue([]),
    getVotes: vi.fn().mockResolvedValue({ votes: [] }),
  },
}));

describe('ActivityFeedPage responsive containment', () => {
  it('renders the bill explanation instead of labeling an activity note as the summary', async () => {
    vi.mocked(apiClient.getRecentActions).mockResolvedValueOnce([
      {
        id: 101,
        person_id: 'test_member',
        title: 'Example Act',
        summary: 'Cosponsored bill: HR 99991',
        date: '2026-12-05T00:00:00Z',
        source_url: null,
        bill_congress: 119,
        bill_type: 'hr',
        bill_number: '99991',
        bill_status: 'introduced',
        bill_title: 'Example Act',
        bill_summary: 'This bill expands eligibility for the example federal program.',
      },
    ]);

    render(
      <MemoryRouter>
        <ActivityFeedPage />
      </MemoryRouter>,
    );

    expect(await screen.findByText('This bill expands eligibility for the example federal program.')).toBeTruthy();
    expect(screen.getByText('What this legislation did')).toBeTruthy();
    expect(screen.queryByText('Cosponsored bill: HR 99991')).toBeNull();
  });

  it('uses responsive grid hooks instead of a fixed inline sidebar column', async () => {
    const { container } = render(
      <MemoryRouter>
        <ActivityFeedPage />
      </MemoryRouter>,
    );

    const grid = await screen.findByTestId('activity-feed-grid');
    expect(grid.className).toContain('activity-feed-grid');
    expect(grid.getAttribute('style') || '').not.toContain('grid-template-columns');
    expect(container.querySelector('.activity-content-wrap')).toBeTruthy();
    expect(container.querySelector('.activity-timeline')).toBeTruthy();
    expect(container.querySelector('.activity-votes-sidebar')).toBeTruthy();
  });
});
