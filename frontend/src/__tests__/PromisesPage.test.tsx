import { render, screen } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import PromisesPage from '../pages/PromisesPage';

const api = vi.hoisted(() => ({
  fetchPromiseCandidates: vi.fn(),
  fetchCandidatePromises: vi.fn(),
}));

vi.mock('../api/civic', async () => {
  const actual = await vi.importActual('../api/civic');
  return { ...actual, ...api };
});

const chris = {
  person_id: 'chris_van_hollen',
  bioguide_id: 'V000128',
  display_name: 'Chris Van Hollen',
  chamber: 'senate',
  state: 'MD',
  party: 'D',
  photo_url: null,
  promise_counts: { total: 1, pending: 1, in_progress: 0, partially_fulfilled: 0, fulfilled: 0, broken: 0, retired: 0 },
};

beforeEach(() => {
  api.fetchPromiseCandidates.mockReset();
  api.fetchCandidatePromises.mockReset();
});

describe('PromisesPage', () => {
  it('lists candidates and carries the stable person id into the promise page', async () => {
    api.fetchPromiseCandidates.mockResolvedValue({ total: 1, limit: 600, offset: 0, items: [chris] });
    render(<MemoryRouter initialEntries={['/promises']}><Routes><Route path="/promises" element={<PromisesPage />} /></Routes></MemoryRouter>);

    expect(await screen.findByRole('heading', { name: 'Chris Van Hollen' })).toBeTruthy();
    expect(screen.getByRole('link', { name: /Chris Van Hollen/i }).getAttribute('href')).toBe('/promises/chris_van_hollen');
    expect(screen.getByText('1 sourced commitment')).toBeTruthy();
  });

  it('prepopulates the selected candidate and labels an undated issue-page record as a policy commitment', async () => {
    api.fetchCandidatePromises.mockResolvedValue({
      candidate: chris,
      items: [{
        id: 42,
        person_id: 'chris_van_hollen',
        person_name: 'Chris Van Hollen',
        title: 'Support Maryland agriculture, seafood, rural infrastructure, and research',
        description: 'Official issue-page commitment.',
        source_url: 'https://www.vanhollen.senate.gov/about/issues/agriculture',
        promise_date: null,
        category: 'agriculture',
        status: 'pending',
        retire_reason: null,
        progress: 0,
        confidence_score: null,
        hot_score: null,
        linked_bill_ids: [],
        linked_action_ids: [],
        milestones: [],
        created_at: '2026-12-04T00:00:00Z',
      }],
    });
    render(<MemoryRouter initialEntries={['/promises/chris_van_hollen']}><Routes><Route path="/promises/:personId" element={<PromisesPage />} /></Routes></MemoryRouter>);

    expect(await screen.findByRole('heading', { name: 'Chris Van Hollen' })).toBeTruthy();
    expect(screen.getByText('Official policy commitment')).toBeTruthy();
    expect(screen.getByText(/Not scored yet/)).toBeTruthy();
    expect(screen.getByRole('link', { name: /View evidence/i }).getAttribute('href')).toBe('/promises/chris_van_hollen/42');
  });
});

