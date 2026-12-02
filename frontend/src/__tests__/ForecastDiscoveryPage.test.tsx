import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';

import ForecastDiscoveryPage, { billBullets } from '../pages/ForecastDiscoveryPage';

afterEach(() => vi.unstubAllGlobals());

it('uses a single-column forecast list with accessible green Yes and red No choices', async () => {
  const community = { privacy_threshold: 5, items: [{
    id: 1, market_type: 'bill', subject_id: 'hr2725-119', question: 'Will H.R. 2725 become law?',
    bill_title: 'Civic Testing Act',
    bill_summary: 'This bill creates a civic testing program. It establishes public reporting. It funds implementation. This fourth sentence should not appear.',
    options: [{ key: 'yes', label: 'Yes', responses: null, share: null }, { key: 'no', label: 'No', responses: null, share: null }],
    status: 'open', closes_at: '2027-01-03T00:00:00Z', source_url: 'https://www.congress.gov/bill/119th-congress/house-bill/2725',
    response_count: null, privacy_threshold: 5, current_user_choice: null, resolved_option: null, resolution_source_url: null, resolution_reason: null, resolved_at: null, rules: 'No money.',
  }] };
  const external = { provider: 'polymarket', total: 1, items: [{
    id: 2, provider_market_id: 'pm-2', question: 'Will Candidate A win?',
    outcomes: [{ key: 'yes', label: 'Yes', probability: 61, responses: null, share: null }, { key: 'no', label: 'No', probability: 39, responses: null, share: null }],
    volume: 5000, liquidity: 2000, closes_at: '2027-01-03T00:00:00Z',
    source_url: 'https://polymarket.com/event/candidate-a', observed_at: '2026-08-30T11:00:00Z',
    quality_score: 100, matched_market_id: null, label: 'Polymarket market-implied probability',
    response_count: null, privacy_threshold: 5, current_user_choice: null, rules: 'No money.',
  }] };
  const savedExternal = { ...external.items[0], current_user_choice: 'yes' };
  const fetchMock = vi.fn((url: string, init?: RequestInit) => Promise.resolve({
    ok: true,
    json: async () => url.includes('/forecasts/external/2') && init?.method === 'PUT'
      ? savedExternal
      : url.includes('/forecasts/external') ? external : community,
  }));
  vi.stubGlobal('fetch', fetchMock);

  render(<MemoryRouter><ForecastDiscoveryPage /></MemoryRouter>);

  expect(await screen.findByRole('heading', { name: 'Will H.R. 2725 become law?' })).toBeTruthy();
  expect(screen.getByText('What this bill does')).toBeTruthy();
  const billPoints = screen.getByRole('list', { name: 'Key points about Civic Testing Act' });
  expect(billPoints.querySelectorAll('li')).toHaveLength(4);
  expect(screen.getByText('This bill creates a civic testing program.')).toBeTruthy();
  expect(screen.getByText('This fourth sentence should not appear.')).toBeTruthy();
  expect(screen.getByText('Private until 5 responses')).toBeTruthy();
  expect(screen.queryByText(/1 response/)).toBeNull();
  expect(screen.getByRole('region', { name: 'Open forecasts' }).className).toContain('grid-cols-1');
  expect(screen.getByRole('button', { name: 'Predict Yes' }).className).toContain('bg-[#0F291E]');
  expect(screen.getByRole('button', { name: 'Predict No' }).className).toContain('bg-[#2B1418]');
  expect(screen.getByRole('link', { name: 'Open tracked bill' }).getAttribute('href')).toBe('/politics/bill/hr2725-119');
  expect(await screen.findByRole('heading', { name: 'Will Candidate A win?' })).toBeTruthy();
  const externalYes = screen.getByRole('button', { name: 'Predict Yes: Will Candidate A win?' });
  expect(externalYes.className).toContain('bg-[#0F291E]');
  expect(screen.getByRole('button', { name: 'Predict No: Will Candidate A win?' }).className).toContain('bg-[#2B1418]');
  fireEvent.click(externalYes);
  await waitFor(() => expect(fetchMock).toHaveBeenCalledWith(expect.stringContaining('/forecasts/external/2'), expect.objectContaining({ method: 'PUT' })));
  await waitFor(() => expect(screen.getByRole('button', { name: 'Predict Yes: Will Candidate A win?' }).getAttribute('aria-pressed')).toBe('true'));
  expect(screen.getByText(/Your private choice is saved/)).toBeTruthy();

  fireEvent.click(screen.getByRole('button', { name: 'Elections' }));
  await waitFor(() => expect(fetchMock).toHaveBeenLastCalledWith(expect.stringContaining('/forecasts?market_type=election'), expect.anything()));
});

describe('billBullets', () => {
  it('provides three useful points when no detailed summary is available', () => {
    expect(billBullets(null, 'Back-to-School Supplies Affordability Act')).toEqual([
      'Official title: Back-to-School Supplies Affordability Act.',
      'A detailed nonpartisan summary is not available yet.',
      'Open the tracked bill to review its official text, sponsors, status, and latest congressional actions.',
    ]);
  });

  it('caps long official summaries at ten points', () => {
    const summary = Array.from({ length: 12 }, (_, index) => `Official summary point ${index + 1}.`).join(' ');
    expect(billBullets(summary, 'Long Bill')).toHaveLength(10);
  });
});

