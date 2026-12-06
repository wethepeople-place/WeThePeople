import { fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, expect, it, vi } from 'vitest';

import AgendaPage from '../pages/AgendaPage';

afterEach(() => vi.unstubAllGlobals());

const mockAgenda = () => {
  const items = Array.from({ length: 20 }, (_, index) => ({
    rank: index + 1,
    slug: index === 0 ? 'immigration' : index === 5 ? 'housing-rent' : index === 6 ? 'health-care' : `issue-${index + 1}`,
    title: index === 0 ? 'Immigration' : index === 5 ? 'Housing & Rent' : index === 6 ? 'Health Care' : `Issue ${index + 1}`,
    summary: 'A sourced public priority.', evidence_note: null, evidence_series_count: 0, bill_count: 0,
    latest_evidence_date: null, priority_share: Math.max(7, 44 - index * 2),
    priority_note: `${Math.max(7, 44 - index * 2)}% named this as a 2026 government priority`, community_score: null,
  }));
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
    ok: true,
    json: async () => ({
      total: 20,
      methodology: { kind: 'public_priorities_poll', label: '2026 public priorities', description: 'Ranked by a national poll.', community_ranked: false, sample_size: 1146, survey_start: '2025-12-04', survey_end: '2025-12-08', margin_of_error_points: 4, source_url: 'https://apnorc.org/example', publisher: 'AP-NORC', question: 'Name up to five.', tie_break: 'Published category order.', updated_at: '2025-12-08' },
      items,
      additional_items: [{ slug: 'hemp-cannabis', title: 'Hemp & Cannabis', summary: 'Policy on hemp and cannabis.' }],
      posting_topics: [
        { slug: 'hemp-cannabis', title: 'Hemp & Cannabis', summary: 'Policy on hemp and cannabis.' },
        { slug: 'uncategorized', title: 'New / Uncategorized', summary: 'A temporary home for new civic agendas.' },
      ],
    }),
  }));
};

it('renders all 20 sourced public-priority issues by default', async () => {
  mockAgenda();
  render(<MemoryRouter><AgendaPage /></MemoryRouter>);

  expect(await screen.findByRole('heading', { name: 'Immigration' })).toBeTruthy();
  expect(screen.getByRole('heading', { name: 'Housing & Rent' })).toBeTruthy();
  expect(screen.getByRole('heading', { name: 'Hemp & Cannabis' })).toBeTruthy();
  expect(screen.getByText(/1,146 U.S. adults/)).toBeTruthy();
  expect(screen.getByText(/Respondents could name up to five priorities/)).toBeTruthy();
  expect(screen.queryByRole('button', { name: /Show .* more issues/ })).toBeNull();
  expect(screen.getByRole('link', { name: 'Open Housing & Rent issue page' }).getAttribute('href')).toBe('/issues/housing-rent');
  expect(screen.getByRole('link', { name: 'Open Hemp & Cannabis issue page' }).getAttribute('href')).toBe('/issues/hemp-cannabis');
  const hempCardLink = screen.getByRole('link', { name: 'Open Hemp & Cannabis issue page' });
  expect(hempCardLink.classList.contains('absolute')).toBe(true);
  expect(hempCardLink.classList.contains('inset-0')).toBe(true);
  expect(screen.getByLabelText('Hemp & Cannabis actions').classList.contains('z-10')).toBe(true);
  expect(screen.getByRole('link', { name: 'Immigration videos' }).getAttribute('href')).toBe('/issues/immigration#watch');
  expect(screen.getByRole('link', { name: 'Immigration bills' }).getAttribute('href')).toBe('/issues/immigration#legislation');
  const immigrationCardLink = screen.getByRole('link', { name: 'Open Immigration issue page' });
  expect(immigrationCardLink.getAttribute('href')).toBe('/issues/immigration');
  expect(immigrationCardLink.classList.contains('absolute')).toBe(true);
  expect(immigrationCardLink.classList.contains('inset-0')).toBe(true);
  const housingCardLink = screen.getByRole('link', { name: 'Open Housing & Rent issue page' });
  expect(housingCardLink.classList.contains('absolute')).toBe(true);
  expect(housingCardLink.classList.contains('inset-0')).toBe(true);
  expect(screen.getByLabelText('Immigration actions').classList.contains('z-10')).toBe(true);
  expect(screen.getByRole('link', { name: 'Act on Immigration' }).getAttribute('href')).toBe('/act?target_type=issue&target_id=immigration');
  expect(screen.queryByRole('link', { name: 'Propose an issue' })).toBeNull();
  expect(screen.getByRole('link', { name: /View AP-NORC source/ }).getAttribute('href')).toBe('https://apnorc.org/example');
  const sectionHeadings = screen.getAllByRole('heading', { level: 2 }).map((heading) => heading.textContent);
  expect(sectionHeadings.indexOf('The top three')).toBeLessThan(sectionHeadings.indexOf('Community-added agendas'));
  expect(sectionHeadings.indexOf('Community-added agendas')).toBeLessThan(sectionHeadings.indexOf('All priorities'));
});

it('searches and filters agenda priorities', async () => {
  mockAgenda();
  render(<MemoryRouter><AgendaPage /></MemoryRouter>);
  await screen.findByRole('heading', { name: 'Immigration' });

  fireEvent.change(screen.getByRole('searchbox', { name: 'Search priorities' }), { target: { value: 'Housing' } });
  expect(screen.getByRole('heading', { name: 'Housing & Rent' })).toBeTruthy();
  expect(screen.queryByRole('heading', { name: 'Immigration' })).toBeNull();
  expect(screen.getByText('1 agenda item found')).toBeTruthy();

  fireEvent.change(screen.getByRole('searchbox', { name: 'Search priorities' }), { target: { value: 'hemp' } });
  expect(screen.getByRole('heading', { name: 'Hemp & Cannabis' })).toBeTruthy();
  expect(screen.getByText('1 agenda item found')).toBeTruthy();

  fireEvent.click(screen.getByRole('button', { name: 'Clear search' }));
  fireEvent.click(screen.getByRole('button', { name: 'Health & well-being' }));
  expect(screen.getByRole('heading', { name: 'Health Care' })).toBeTruthy();
  expect(screen.queryByRole('heading', { name: 'Housing & Rent' })).toBeNull();
});

