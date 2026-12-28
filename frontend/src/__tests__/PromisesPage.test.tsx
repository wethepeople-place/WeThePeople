import { fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import PromisesPage from '../pages/PromisesPage';

vi.mock('../contexts/AuthContext', () => ({ useAuth: () => ({ isAuthenticated: false }) }));

const api = vi.hoisted(() => ({
  fetchPromiseCandidates: vi.fn(),
  fetchCandidatePromises: vi.fn(),
  fetchPromisePublicRecord: vi.fn(),
}));

vi.mock('../api/civic', async () => {
  const actual = await vi.importActual('../api/civic');
  return { ...actual, ...api };
});

vi.mock('../components/FollowButton', () => ({
  default: ({ entityId }: { entityId: string }) => <button type="button">Follow promise {entityId}</button>,
}));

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

const aaron = {
  ...chris,
  person_id: 'aaron_bean',
  bioguide_id: 'B001298',
  display_name: 'Aaron Bean',
  chamber: 'house',
  state: 'FL',
  party: 'R',
  promise_counts: { ...chris.promise_counts, total: 0, pending: 0 },
};

beforeEach(() => {
  api.fetchPromiseCandidates.mockReset();
  api.fetchCandidatePromises.mockReset();
  api.fetchPromisePublicRecord.mockReset();
  api.fetchPromisePublicRecord.mockResolvedValue({ activity: [], votes: [] });
});

describe('PromisesPage', () => {
  it('lists candidates and carries the stable person id into the promise page', async () => {
    api.fetchPromiseCandidates.mockResolvedValue({ total: 1, limit: 600, offset: 0, items: [chris] });
    render(<MemoryRouter initialEntries={['/promises']}><Routes><Route path="/promises" element={<PromisesPage />} /></Routes></MemoryRouter>);

    expect((await screen.findAllByRole('heading', { name: 'Chris Van Hollen' })).length).toBeGreaterThan(0);
    expect(screen.getByRole('link', { name: /View promises for Chris Van Hollen/i }).getAttribute('href')).toBe('/promises/chris_van_hollen');
    expect(screen.getByText('1 sourced commitment')).toBeTruthy();
    expect(screen.getByText('Officials tracked')).toBeTruthy();
    expect(screen.getByText('Sourced pledges')).toBeTruthy();
    expect(screen.getAllByText('MD / senate / Democrat').length).toBeGreaterThan(0);
  });

  it('prefills the candidate search from the URL', async () => {
    api.fetchPromiseCandidates.mockResolvedValue({ total: 2, limit: 600, offset: 0, items: [aaron, chris] });
    render(<MemoryRouter initialEntries={['/promises?search=Chris%20Van%20Hollen']}><Routes><Route path="/promises" element={<PromisesPage />} /></Routes></MemoryRouter>);

    expect(await screen.findByText('Showing 1 of 1 matching candidates')).toBeTruthy();
    expect((screen.getByRole('textbox', { name: 'Search candidates' }) as HTMLInputElement).value).toBe('Chris Van Hollen');
    expect(screen.queryByRole('heading', { name: 'Aaron Bean' })).toBeNull();
    expect(screen.getByRole('link', { name: /View promises for Chris Van Hollen/i })).toBeTruthy();
  });

  it('filters the directory to candidates with sourced commitments', async () => {
    api.fetchPromiseCandidates.mockResolvedValue({ total: 2, limit: 600, offset: 0, items: [aaron, chris] });
    render(<MemoryRouter initialEntries={['/promises']}><Routes><Route path="/promises" element={<PromisesPage />} /></Routes></MemoryRouter>);

    expect(await screen.findByRole('heading', { name: 'Aaron Bean' })).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Has sourced commitments' }));
    expect(screen.queryByRole('heading', { name: 'Aaron Bean' })).toBeNull();
    expect(screen.getByRole('link', { name: /View promises for Chris Van Hollen/i })).toBeTruthy();
  });

  it('separates promise outcomes from reviewed bills and votes', async () => {
    api.fetchPromisePublicRecord.mockResolvedValue({
      activity: [{
        bill_id: 's971-119', role: 'sponsor', congress: 119, bill_type: 'S', bill_number: 971,
        title: 'Chesapeake Bay Conservation Acceleration Act of 2025', policy_area: 'Environmental Protection',
        status: 'in_committee', latest_action: 'Referred to committee', latest_action_date: '2025-03-12',
        summary: 'Supports Chesapeake Bay conservation.', congress_url: null,
      }],
      votes: [{
        vote_id: 600, congress: 119, chamber: 'Senate', roll_number: 270, vote_date: '2026-11-19',
        question: 'On Passage of H.R. 2347', result: 'Bill Passed', position: 'Nay',
        related_bill_congress: 119, related_bill_type: 'HR', related_bill_number: 2347,
        bill_title: 'Bipartisan American Affordability and Jobs Act of 2026',
        bill_summary: 'Changes Clean Water Act protections affecting the Chesapeake Bay. It also modifies federal permitting rules.', ai_summary: null,
      }],
    });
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
    expect(screen.getByText('Promises made')).toBeTruthy();
    expect(screen.getByText('Kept')).toBeTruthy();
    expect(screen.getByText('Broken')).toBeTruthy();
    expect(screen.getByText('Pending')).toBeTruthy();
    expect(screen.getByText('Votes and sponsored bills vs. promises')).toBeTruthy();
    expect(screen.getByText(/Kept and Broken measure authenticity/)).toBeTruthy();
    expect(screen.getByText('How sponsored bills and votes line up')).toBeTruthy();
    expect(screen.getByRole('link', { name: 'Chesapeake Bay Conservation Acceleration Act of 2025' })).toBeTruthy();
    expect(screen.getByText(/Sponsored legislation addressing/)).toBeTruthy();
    expect(screen.getByRole('link', { name: 'On Passage of H.R. 2347' })).toBeTruthy();
    expect(screen.getByText('Voted Nay')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Follow promise 42' })).toBeTruthy();
    expect(screen.getByRole('link', { name: /View full evidence/i }).getAttribute('href')).toBe('/promises/chris_van_hollen/42');
  });

  it('shows complete campaign coverage and explicit-evidence rules for Lawler', async () => {
    const lawler = {
      ...chris,
      person_id: 'michael_lawler',
      bioguide_id: 'L000599',
      display_name: 'Michael Lawler',
      chamber: 'house',
      state: 'NY',
      party: 'R',
      promise_counts: { total: 15, pending: 15, in_progress: 0, partially_fulfilled: 0, fulfilled: 0, broken: 0, retired: 0 },
    };
    api.fetchCandidatePromises.mockResolvedValue({
      candidate: lawler,
      items: [{
        id: 16,
        person_id: 'michael_lawler',
        person_name: 'Michael Lawler',
        title: 'Make healthcare more affordable and accessible',
        description: 'Lower healthcare costs and expand access.',
        source_url: 'https://www.lawlerforcongress.com/issues/',
        promise_date: null,
        category: 'healthcare',
        status: 'pending',
        retire_reason: null,
        progress: 0,
        confidence_score: null,
        hot_score: null,
        linked_bill_ids: ['hr1878-119'],
        linked_action_ids: [],
        milestones: [],
        created_at: '2026-12-07T00:00:00Z',
      }],
    });
    api.fetchPromisePublicRecord.mockResolvedValue({ activity: [], votes: [] });

    render(<MemoryRouter initialEntries={['/promises/michael_lawler']}><Routes><Route path="/promises/:personId" element={<PromisesPage />} /></Routes></MemoryRouter>);

    expect(await screen.findByRole('heading', { name: 'Michael Lawler' })).toBeTruthy();
    expect(screen.getByText('Promises made')).toBeTruthy();
    expect(screen.getByText('Kept')).toBeTruthy();
    expect(screen.getByText('Broken')).toBeTruthy();
    expect(screen.getByText('Pending')).toBeTruthy();
    expect(screen.getByText('15')).toBeTruthy();
    expect(screen.getByText('Official campaign platform')).toBeTruthy();
    expect(screen.getByText('What would count as kept?')).toBeTruthy();
    expect(screen.getByText('Votes and sponsored bills vs. promises')).toBeTruthy();
    expect(screen.getByText('No action has passed editorial review for this promise yet. It remains pending-not kept or broken.')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Follow promise 16' })).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'How this was assessed' }));
    expect(screen.getByRole('dialog', { name: 'How this was assessed' })).toBeTruthy();
    expect(screen.getByText(/15 of 15 platform sections were reviewed/)).toBeTruthy();
    expect(screen.getAllByText('0').length).toBeGreaterThan(0);
    expect(screen.getByText('Promises assessed')).toBeTruthy();
  });

  it('scrolls the detail card into view when a different desktop promise is selected', async () => {
    const scrollIntoView = vi.fn();
    Object.defineProperty(Element.prototype, 'scrollIntoView', { configurable: true, value: scrollIntoView });
    const basePromise = {
      person_id: 'chris_van_hollen',
      person_name: 'Chris Van Hollen',
      description: 'Official issue-page commitment.',
      source_url: 'https://example.com/issues',
      promise_date: null,
      category: 'economy',
      status: 'pending',
      retire_reason: null,
      progress: 0,
      confidence_score: null,
      hot_score: null,
      linked_bill_ids: [],
      linked_action_ids: [],
      milestones: [],
      created_at: '2026-12-07T00:00:00Z',
    };
    api.fetchCandidatePromises.mockResolvedValue({
      candidate: { ...chris, promise_counts: { ...chris.promise_counts, total: 2, pending: 2 } },
      items: [
        { ...basePromise, id: 1, title: 'First campaign promise' },
        { ...basePromise, id: 2, title: 'Second campaign promise' },
      ],
    });

    render(<MemoryRouter initialEntries={['/promises/chris_van_hollen']}><Routes><Route path="/promises/:personId" element={<PromisesPage />} /></Routes></MemoryRouter>);

    fireEvent.click(await screen.findByRole('button', { name: /Second campaign promise/i }));
    expect(scrollIntoView).toHaveBeenCalledWith({ behavior: 'smooth', block: 'start' });
    expect(screen.getByRole('heading', { name: 'Second campaign promise' })).toBeTruthy();
  });
});



