import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it } from 'vitest';

import { interleaveOfficialUpdates, type GovernmentFeedEvent } from '../api/governmentFeed';
import OfficialFeedCard from '../components/OfficialFeedCard';

const event: GovernmentFeedEvent = {
  id: 'bill-action:44',
  event_type: 'bill_passed_house',
  label: 'Passed the House',
  headline: 'H.R. 2041: Housing Supply Act',
  summary: 'Passed House by recorded vote.',
  occurred_at: '2026-12-10T00:00:00Z',
  importance: 82,
  bill_id: 'hr2041-119',
  bill_display: 'H.R. 2041',
  bill_title: 'Housing Supply Act',
  person: null,
  issue: { slug: 'housing-rent', title: 'Housing & Rent' },
  source_label: 'Congress.gov',
  source_url: 'https://www.congress.gov/bill/119th-congress/house-bill/2041',
};

describe('OfficialFeedCard', () => {
  it('matches the current feed card and clearly identifies official sourcing', () => {
    const { container } = render(<MemoryRouter><OfficialFeedCard item={event} topics={[event.issue!]} /></MemoryRouter>);
    const card = container.querySelector('[data-official-event-id="bill-action:44"]');
    expect(card?.className).toContain('rounded-xl');
    expect(card?.className).toContain('bg-[#161C28]');
    expect(screen.getByText('Official congressional update � Dec 10, 2026')).toBeTruthy();
    expect(screen.getByText('Passed the House')).toBeTruthy();
    expect(screen.getByRole('link', { name: 'View bill' }).getAttribute('href')).toBe('/politics/bill/hr2041-119');
    expect(screen.getByRole('link', { name: 'Congress.gov' }).getAttribute('href')).toBe(event.source_url);
    expect(screen.getByRole('button', { name: 'Share this official update' })).toBeTruthy();
  });

  it('limits official cards to one after each three organic cards', () => {
    expect(interleaveOfficialUpdates(['a', 'b', 'c', 'd', 'e', 'f'], ['g1', 'g2'])).toEqual([
      'a', 'b', 'c', 'g1', 'd', 'e', 'f', 'g2',
    ]);
  });
});


