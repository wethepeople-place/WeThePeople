import { fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, expect, it } from 'vitest';

import AgendaPreferenceQuiz from '../components/AgendaPreferenceQuiz';

const items = Array.from({ length: 20 }, (_, index) => ({
  rank: index + 1,
  slug: `issue-${index + 1}`,
  title: `Issue ${index + 1}`,
  summary: `Summary for issue ${index + 1}.`,
  evidence_note: null,
  evidence_series_count: 0,
  bill_count: 0,
  latest_evidence_date: null,
  priority_share: 44 - index,
  priority_note: `${44 - index}% named this priority`,
  community_score: null,
}));

beforeEach(() => window.localStorage.clear());
afterEach(() => window.localStorage.clear());

it('automatically opens only once on a device', async () => {
  const firstVisit = render(<MemoryRouter><AgendaPreferenceQuiz items={items} /></MemoryRouter>);

  expect(await screen.findByRole('dialog')).toBeTruthy();
  expect(window.localStorage.getItem('wtp_agenda_quiz_seen_v1')).toBe('true');
  firstVisit.unmount();

  render(<MemoryRouter><AgendaPreferenceQuiz items={items} /></MemoryRouter>);
  expect(screen.queryByRole('dialog')).toBeNull();
});

it('automatically replaces each group of three and saves the final ranking', async () => {
  render(<MemoryRouter><AgendaPreferenceQuiz items={items} /></MemoryRouter>);

  expect(await screen.findByRole('dialog')).toBeTruthy();
  fireEvent.click(screen.getByRole('button', { name: /Start - about 20 seconds/i }));
  expect(screen.getByText('Round 1 of 10')).toBeTruthy();
  expect(screen.getByRole('button', { name: 'Choose Issue 1' })).toBeTruthy();
  expect(screen.getByRole('button', { name: 'Choose Issue 8' })).toBeTruthy();
  expect(screen.getByRole('button', { name: 'Choose Issue 15' })).toBeTruthy();

  fireEvent.click(screen.getByRole('button', { name: 'Choose Issue 1' }));
  expect(screen.getByText('Round 2 of 10')).toBeTruthy();
  fireEvent.click(screen.getByRole('button', { name: 'Undo' }));
  expect(screen.getByText('Round 1 of 10')).toBeTruthy();

  for (let round = 0; round < 10; round += 1) {
    const firstChoice = screen.getAllByRole('button', { name: /^Choose Issue/ })[0];
    expect(firstChoice).toBeTruthy();
    fireEvent.click(firstChoice!);
  }

  expect(screen.getByRole('heading', { name: 'This is your agenda.' })).toBeTruthy();
  const stored = JSON.parse(window.localStorage.getItem('wtp_agenda_preferences_v1') || '{}');
  expect(stored.version).toBe(1);
  expect(stored.rankedSlugs).toHaveLength(20);
});

it('lets a returning user reopen the quiz from their saved agenda', async () => {
  window.localStorage.setItem('wtp_agenda_quiz_seen_v1', 'true');
  window.localStorage.setItem('wtp_agenda_preferences_v1', JSON.stringify({
    version: 1,
    rankedSlugs: ['issue-3', 'issue-5', 'issue-7'],
    completedAt: '2026-12-06T00:00:00.000Z',
  }));

  render(<MemoryRouter><AgendaPreferenceQuiz items={items} /></MemoryRouter>);

  expect(screen.queryByRole('dialog')).toBeNull();
  expect(await screen.findByRole('heading', { name: 'Your top priorities' })).toBeTruthy();
  expect(screen.getByText('Issue 3')).toBeTruthy();
  fireEvent.click(screen.getByRole('button', { name: 'View all 20' }));
  expect(screen.getByRole('heading', { name: 'My agenda' })).toBeTruthy();
  expect(screen.getByRole('list', { name: 'Your ranked agenda' }).querySelectorAll('li')).toHaveLength(20);
  fireEvent.click(screen.getByRole('button', { name: 'Move Issue 3 down' }));
  const adjusted = JSON.parse(window.localStorage.getItem('wtp_agenda_preferences_v1') || '{}');
  expect(adjusted.rankedSlugs).toHaveLength(20);
  expect(adjusted.rankedSlugs.slice(0, 3)).toEqual(['issue-5', 'issue-3', 'issue-7']);
  fireEvent.click(screen.getByRole('button', { name: 'Done' }));
  fireEvent.click(screen.getByRole('button', { name: 'Retake quiz' }));
  expect(screen.getByRole('dialog')).toBeTruthy();
});

it('opens from the global Choose Priorities link even when the welcome was already seen', async () => {
  window.localStorage.setItem('wtp_agenda_quiz_seen_v1', 'true');
  render(<MemoryRouter initialEntries={['/agenda?quiz=1']}><AgendaPreferenceQuiz items={items} /></MemoryRouter>);

  expect(await screen.findByRole('dialog')).toBeTruthy();
  expect(screen.getByRole('button', { name: /Start - about 20 seconds/i })).toBeTruthy();
});



it('includes community agendas in the quiz and complete personal ranking', async () => {
  const communityItems = [
    { rank: 21, slug: 'hemp-cannabis', title: 'Hemp & Cannabis', summary: 'Hemp and cannabis policy.', evidence_note: null },
    { rank: 22, slug: 'police-conduct', title: 'Police Conduct', summary: 'Police accountability and oversight.', evidence_note: null },
    { rank: 23, slug: 'ai-safety', title: 'AI Safety', summary: 'Safe and accountable artificial intelligence.', evidence_note: null },
    { rank: 24, slug: 'wars', title: 'Wars', summary: 'War powers, armed conflicts, diplomacy, and peace.', evidence_note: null },
  ];

  render(<MemoryRouter><AgendaPreferenceQuiz items={[...items, ...communityItems]} /></MemoryRouter>);

  fireEvent.click(await screen.findByRole('button', { name: /Start - about 20 seconds/i }));
  expect(screen.getByText('Round 1 of 11')).toBeTruthy();

  for (let round = 0; round < 11; round += 1) {
    const firstChoice = screen.getAllByRole('button', { name: /^Choose / })[0];
    expect(firstChoice).toBeTruthy();
    fireEvent.click(firstChoice!);
  }

  const stored = JSON.parse(window.localStorage.getItem('wtp_agenda_preferences_v1') || '{}');
  expect(stored.rankedSlugs).toHaveLength(24);
  expect(stored.rankedSlugs).toContain('hemp-cannabis');
  expect(stored.rankedSlugs).toContain('police-conduct');
  expect(stored.rankedSlugs).toContain('ai-safety');
  expect(stored.rankedSlugs).toContain('wars');
});
