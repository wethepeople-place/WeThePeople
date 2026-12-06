
import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { apiClient } from '../api/client';
import ActivityFeedPage from '../pages/ActivityFeedPage';

vi.mock('../components/SectorHeader', () => ({ PoliticsSectorHeader: () => null }));
vi.mock('../api/client', () => ({ apiClient: { getRecentActivity: vi.fn() } }));

const emptyFeed = {
  events: [],
  generated_at: '2026-12-05T15:00:00Z',
  latest_event_at: null,
  auto_refresh_seconds: 300,
  sources: [],
};

describe('ActivityFeedPage', () => {
  beforeEach(() => {
    vi.mocked(apiClient.getRecentActivity).mockReset();
    vi.mocked(apiClient.getRecentActivity).mockResolvedValue(emptyFeed);
  });

  it('renders an authoritative bill action and its bill explanation', async () => {
    vi.mocked(apiClient.getRecentActivity).mockResolvedValueOnce({
      ...emptyFeed,
      latest_event_at: '2026-12-05T00:00:00Z',
      events: [{
        id: 'bill-action:test',
        event_type: 'bill_action',
        date: '2026-12-05T00:00:00Z',
        title: 'Example Act',
        summary: 'Referred to the House Committee on Education and Workforce.',
        source_url: 'https://www.congress.gov/bill/119th-congress/house-bill/99991',
        chamber: 'House',
        committee: 'House Committee on Education and Workforce',
        action_code: null,
        bill_congress: 119,
        bill_type: 'hr',
        bill_number: 99991,
        bill_status: 'in_committee',
        bill_title: 'Example Act',
        bill_summary: 'This bill expands eligibility for the example federal program.',
        result: null,
        roll_number: null,
        yea_count: null,
        nay_count: null,
        not_voting_count: null,
        present_count: null,
      }],
    });

    render(<MemoryRouter><ActivityFeedPage /></MemoryRouter>);

    expect(await screen.findByText('Referred to the House Committee on Education and Workforce.')).toBeTruthy();
    expect(screen.getByText('What this legislation does')).toBeTruthy();
    expect(screen.getByText('This bill expands eligibility for the example federal program.')).toBeTruthy();
  });

  it('renders vote totals in the unified timeline', async () => {
    vi.mocked(apiClient.getRecentActivity).mockResolvedValueOnce({
      ...emptyFeed,
      events: [{
        id: 'vote:1', event_type: 'vote', date: '2026-12-05', title: 'On Passage', summary: null,
        source_url: null, chamber: 'house', committee: null, action_code: null,
        bill_congress: 119, bill_type: 'hr', bill_number: 42, bill_status: 'passed_house',
        bill_title: 'Example Act', bill_summary: null, result: 'Passed', roll_number: 88,
        yea_count: 220, nay_count: 210, not_voting_count: 5, present_count: 0,
      }],
    });

    render(<MemoryRouter><ActivityFeedPage /></MemoryRouter>);
    expect(await screen.findByText('220 Yea')).toBeTruthy();
    expect(screen.getByText('210 Nay')).toBeTruthy();
    expect(screen.getByText('Passed')).toBeTruthy();
  });

  it('keeps the responsive grid hooks and displays source freshness', async () => {
    vi.mocked(apiClient.getRecentActivity).mockResolvedValueOnce({
      ...emptyFeed,
      sources: [{
        job: 'sync_congress_legislation', label: 'Congress.gov bill actions', status: 'healthy',
        last_run: '2026-12-05T14:00:00Z', expected_interval_hours: 6,
      }],
    });
    const { container } = render(<MemoryRouter><ActivityFeedPage /></MemoryRouter>);

    const grid = await screen.findByTestId('activity-feed-grid');
    expect(grid.className).toContain('activity-feed-grid');
    expect(container.querySelector('.activity-content-wrap')).toBeTruthy();
    expect(container.querySelector('.activity-timeline')).toBeTruthy();
    expect(container.querySelector('.activity-votes-sidebar')).toBeTruthy();
    expect(screen.getByText('Congress.gov bill actions')).toBeTruthy();
    expect(screen.getByText('healthy')).toBeTruthy();
  });
});
