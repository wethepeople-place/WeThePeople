import { fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter, useLocation } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';

import FeedTopicPicker from '../components/FeedTopicPicker';

const topics = [
  { slug: 'wars', title: 'Wars' },
  { slug: 'immigration', title: 'Immigration' },
  { slug: 'the-economy', title: 'The Economy' },
  { slug: 'health-care-reform', title: 'Health Care Reform' },
  { slug: 'cost-of-living', title: 'Cost of Living' },
];

function Location() {
  const location = useLocation();
  return <output aria-label="Current location">{location.pathname}{location.search}</output>;
}

function renderPicker() {
  return render(<MemoryRouter initialEntries={['/?issue=wars']}>
    <FeedTopicPicker currentTopic={topics[0]} topics={topics} />
    <Location />
  </MemoryRouter>);
}

describe('FeedTopicPicker', () => {
  it('filters the topic list from the search field and opens the selected topic', () => {
    renderPicker();

    fireEvent.click(screen.getByRole('button', { name: 'Choose feed topic from Wars' }));
    const search = screen.getByRole('searchbox', { name: 'Search topics' });
    expect(document.activeElement).toBe(search);

    fireEvent.change(search, { target: { value: 'health' } });
    expect(screen.getByRole('option', { name: 'Health Care Reform' })).toBeTruthy();
    expect(screen.queryByRole('option', { name: 'Immigration' })).toBeNull();

    fireEvent.click(screen.getByRole('option', { name: 'Health Care Reform' }));
    expect(screen.getByRole('status', { name: 'Current location' }).textContent).toBe('/?issue=health-care-reform');
  });

  it('shows a clear empty state without hiding the main feed choices', () => {
    renderPicker();

    fireEvent.click(screen.getByRole('button', { name: 'Choose feed topic from Wars' }));
    fireEvent.change(screen.getByRole('searchbox', { name: 'Search topics' }), { target: { value: 'not a real topic' } });

    expect(screen.getByText('No topics found')).toBeTruthy();
    expect(screen.getByRole('option', { name: 'Watch only Wars' })).toBeTruthy();
    expect(screen.getByRole('option', { name: 'All topics' })).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Add New Agenda' })).toBeTruthy();
  });

  it('does not auto-focus or trigger Safari zoom on touch devices', () => {
    vi.stubGlobal('matchMedia', vi.fn().mockReturnValue({ matches: false }));
    try {
      renderPicker();

      const trigger = screen.getByRole('button', { name: 'Choose feed topic from Wars' });
      fireEvent.click(trigger);
      const search = screen.getByRole('searchbox', { name: 'Search topics' });

      expect(document.activeElement).not.toBe(search);
      expect(search.className).toContain('text-base');
      expect(search.className).toContain('sm:text-sm');
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it('opens the existing agenda composer from the topic menu', () => {
    const onAddAgenda = vi.fn();
    render(<MemoryRouter><FeedTopicPicker currentTopic={topics[0]} topics={topics} onAddAgenda={onAddAgenda} /></MemoryRouter>);

    fireEvent.click(screen.getByRole('button', { name: 'Choose feed topic from Wars' }));
    fireEvent.click(screen.getByRole('button', { name: 'Add New Agenda' }));

    expect(onAddAgenda).toHaveBeenCalledOnce();
    expect(screen.queryByRole('button', { name: 'Add New Agenda' })).toBeNull();
  });
});
