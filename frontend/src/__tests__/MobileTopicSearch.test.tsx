import { fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter, useLocation } from 'react-router-dom';
import { describe, expect, it } from 'vitest';

import MobileTopicSearch from '../components/MobileTopicSearch';

const topics = [
  { slug: 'wars', title: 'Wars' },
  { slug: 'health-care-reform', title: 'Health Care Reform' },
  { slug: 'cost-of-living', title: 'Cost of Living' },
];

function Location() {
  const location = useLocation();
  return <output aria-label="Current location">{location.pathname}{location.search}</output>;
}

function renderSearch() {
  return render(<MemoryRouter initialEntries={['/videos']}>
    <MobileTopicSearch topics={topics} />
    <Location />
  </MemoryRouter>);
}

describe('MobileTopicSearch', () => {
  it('puts topic search directly in the mobile feed and opens the selected topic', () => {
    renderSearch();

    const search = screen.getByRole('searchbox', { name: 'Search topics' });
    fireEvent.focus(search);
    fireEvent.change(search, { target: { value: 'health' } });

    expect(screen.getByRole('option', { name: 'Health Care Reform' })).toBeTruthy();
    expect(screen.queryByRole('option', { name: 'Wars' })).toBeNull();
    fireEvent.click(screen.getByRole('option', { name: 'Health Care Reform' }));
    expect(screen.getByRole('status', { name: 'Current location' }).textContent).toBe('/videos?issue=health-care-reform');
  });

  it('can return to the unfiltered feed', () => {
    renderSearch();

    fireEvent.focus(screen.getByRole('searchbox', { name: 'Search topics' }));
    fireEvent.click(screen.getByRole('option', { name: 'All topics' }));
    expect(screen.getByRole('status', { name: 'Current location' }).textContent).toBe('/videos');
  });
});

