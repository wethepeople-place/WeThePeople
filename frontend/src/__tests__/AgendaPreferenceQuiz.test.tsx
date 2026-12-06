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
  expect(stored.rankedSlugs).toHaveLength(3);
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
  fireEvent.click(screen.getByRole('button', { name: 'Retake quiz' }));
  expect(screen.getByRole('dialog')).toBeTruthy();
});

it('opens from the global Take Quiz link even when the welcome was already seen', async () => {
  window.localStorage.setItem('wtp_agenda_quiz_seen_v1', 'true');
  render(<MemoryRouter initialEntries={['/agenda?quiz=1']}><AgendaPreferenceQuiz items={items} /></MemoryRouter>);

  expect(await screen.findByRole('dialog')).toBeTruthy();
  expect(screen.getByRole('button', { name: /Start - about 20 seconds/i })).toBeTruthy();
});

