import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';

import AgendaPage from '../pages/AgendaPage';

beforeEach(() => {
  window.localStorage.clear();
  window.localStorage.setItem('wtp_agenda_quiz_seen_v1', 'true');
});
afterEach(() => vi.unstubAllGlobals());

const mockAgenda = () => {
  const legacyItems = Array.from({ length: 20 }, (_, index) => ({
    slug: index === 0 ? 'immigration' : index === 5 ? 'housing-rent' : index === 6 ? 'health-care' : `issue-${index + 1}`,
    title: index === 0 ? 'Immigration' : index === 5 ? 'Housing & Rent' : index === 6 ? 'Health Care' : `Issue ${index + 1}`,
    summary: 'A public policy topic.',
  }));
  const nativeTopics = [
    { slug: 'police-conduct', title: 'Police Conduct', summary: 'Police accountability.', yes_count: 14, no_count: 2, total_count: 16, viewer_choice: null },
    { slug: 'ai-safety', title: 'AI Safety', summary: 'Safe artificial intelligence.', yes_count: 9, no_count: 1, total_count: 10, viewer_choice: null },
    { slug: 'hemp-cannabis', title: 'Hemp & Cannabis', summary: 'Policy on hemp and cannabis.', yes_count: 7, no_count: 3, total_count: 10, viewer_choice: null },
    { slug: 'wars', title: 'Wars', summary: 'War powers and diplomacy.', yes_count: 5, no_count: 4, total_count: 9, viewer_choice: null },
  ];
  const rankedItems = [
    ...nativeTopics,
    ...legacyItems.map((item) => ({ slug: item.slug, title: item.title, summary: item.summary, yes_count: 0, no_count: 0, total_count: 0, viewer_choice: null })),
  ].map((item, index) => ({ ...item, agenda_number: index + 1 }));
  const agenda = {
    total: rankedItems.length,
    items: rankedItems,
    posting_topics: [],
  };
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    if (url.includes('/agenda-proposals')) return { ok: true, json: async () => ({ total: 0, items: [] }) } as Response;
    if (url.includes('/importance') && init?.method === 'PUT') return { ok: true, json: async () => ({ issue_slug: 'police-conduct', yes_count: 15, no_count: 2, total_count: 17, viewer_choice: 'yes' }) } as Response;
    return { ok: true, json: async () => agenda } as Response;
  });
  vi.stubGlobal('fetch', fetchMock);
  return fetchMock;
};

it('shows one unified People’s Agenda without source-ranking language', async () => {
  mockAgenda();
  const { container } = render(<MemoryRouter><AgendaPage /></MemoryRouter>);

  expect(await screen.findByRole('heading', { name: 'What should government work on?' })).toBeTruthy();
  expect(container.querySelector('main')?.className).toContain('modern-theme-page');
  expect(screen.getByRole('button', { name: 'Add an agenda' })).toBeTruthy();
  expect(screen.getByRole('heading', { name: 'The People’s Agenda' })).toBeTruthy();
  expect(screen.getByLabelText('Agenda rank 1').textContent).toBe('#1');
  expect(screen.getByLabelText('14 yes responses')).toBeTruthy();
  expect(screen.getByLabelText('2 no responses')).toBeTruthy();
  expect(screen.getByLabelText('Agenda rank 5').textContent).toBe('#5');
  expect(screen.getByRole('heading', { name: 'Immigration' })).toBeTruthy();
  expect(screen.queryByText(/AP-NORC/i)).toBeNull();
  expect(screen.queryByText(/survey/i)).toBeNull();
  expect(screen.queryByText(/44%/)).toBeNull();
});

it('links each agenda card to its topic in the feed', async () => {
  mockAgenda();
  render(<MemoryRouter><AgendaPage /></MemoryRouter>);

  const policeFeed = await screen.findByRole('link', { name: 'Police Conduct feed' });
  expect(policeFeed.textContent?.trim()).toBe('Feed');
  expect(policeFeed.getAttribute('href')).toBe('/?issue=police-conduct');
  expect(screen.getByRole('link', { name: 'AI Safety feed' }).getAttribute('href')).toBe('/?issue=ai-safety');
});

it('records a Yes response and displays the updated backend tally', async () => {
  const fetchMock = mockAgenda();
  render(<MemoryRouter><AgendaPage /></MemoryRouter>);
  const policeHeading = await screen.findByRole('heading', { name: 'Police Conduct' });
  const card = policeHeading.closest('article');
  expect(card).toBeTruthy();

  fireEvent.click(within(card as HTMLElement).getByRole('button', { name: 'Yes' }));

  await waitFor(() => expect(within(card as HTMLElement).getByLabelText('15 yes responses')).toBeTruthy());
  expect(within(card as HTMLElement).getByText('Your answer was recorded.')).toBeTruthy();
  expect(fetchMock).toHaveBeenCalledWith(expect.stringContaining('/issues/police-conduct/importance'), expect.objectContaining({ method: 'PUT', body: JSON.stringify({ choice: 'yes' }) }));
});

it('searches the complete unified topic list', async () => {
  mockAgenda();
  render(<MemoryRouter><AgendaPage /></MemoryRouter>);
  await screen.findByRole('heading', { name: 'Police Conduct' });

  fireEvent.change(screen.getByRole('searchbox', { name: 'Search agenda topics' }), { target: { value: 'Housing' } });
  expect(screen.getByRole('heading', { name: 'Housing & Rent' })).toBeTruthy();
  expect(screen.queryByRole('heading', { name: 'Police Conduct' })).toBeNull();
  expect(screen.getByText('1 topic found')).toBeTruthy();

  fireEvent.change(screen.getByRole('searchbox', { name: 'Search agenda topics' }), { target: { value: 'hemp' } });
  expect(screen.getByRole('heading', { name: 'Hemp & Cannabis' })).toBeTruthy();
  expect(screen.getByText('1 topic found')).toBeTruthy();
});
