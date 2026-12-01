import { afterEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom';

import IssueDetailPage from '../pages/IssueDetailPage';

vi.mock('../contexts/AuthContext', () => ({ useAuth: () => ({ isAuthenticated: false, authedFetch: fetch }) }));

const source = { url: 'https://example.gov/source', publisher: 'Official source', retrieved_at: '2026-11-01T00:00:00Z' };

function LocationProbe() {
  const location = useLocation();
  return <p data-testid="location">{location.pathname}{location.search}</p>;
}

function renderIssue(path = '/issues/immigration') {
  return render(<MemoryRouter initialEntries={[path]}><Routes><Route path="/issues/:slug" element={<IssueDetailPage />} /><Route path="*" element={<LocationProbe />} /></Routes></MemoryRouter>);
}

function mockIssueFetch({ slug = 'immigration', title = 'Immigration', summary = 'Immigration, border policy, DACA, family separation, and ICE.', evidence = [], bills = [], videos = [], federalJobs = [], billTotal = bills.length, videoTotal = videos.length, federalJobTotal = federalJobs.length }: {
  slug?: string; title?: string; summary?: string; evidence?: unknown[]; bills?: unknown[]; videos?: unknown[]; federalJobs?: unknown[]; billTotal?: number; videoTotal?: number; federalJobTotal?: number;
} = {}) {
  vi.stubGlobal('fetch', vi.fn().mockImplementation((input: string) => {
    const url = String(input);
    const payload = url.includes('/discussions/videos/') ? { items: [] }
      : url.includes('/evidence') ? { issue_slug: slug, series: evidence }
      : url.includes('/bills') ? { issue_slug: slug, total: billTotal, bills }
        : url.includes('/federal-jobs') ? { issue_slug: slug, total: federalJobTotal, jobs: federalJobs, source }
          : url.includes('/videos') ? { total: videoTotal, videos }
            : { slug, title, summary };
    return Promise.resolve({ ok: true, json: async () => payload });
  }));
}

describe('IssueDetailPage guided issue journey', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('presents a simple four-step Immigration flow and distinct action destinations', async () => {
    mockIssueFetch();
    renderIssue();

    await waitFor(() => expect(screen.getByRole('heading', { name: 'Immigration' })).toBeTruthy());
    expect(screen.getByText('Step 1 · Understand the data')).toBeTruthy();
    expect(screen.getByText('Step 2 · Learn and discuss')).toBeTruthy();
    expect(screen.getByText('Step 3 · Follow the decisions')).toBeTruthy();
    expect(screen.getByText('Step 4 · Choose an action')).toBeTruthy();
    expect(screen.getByRole('heading', { name: 'Watch and discuss immigration' })).toBeTruthy();
    expect(screen.getByRole('heading', { name: 'Immigration legislation' })).toBeTruthy();
    expect(screen.queryByText('Join this community')).toBeNull();
    expect(screen.queryByText('Discussions')).toBeNull();
    expect(screen.queryByText('Proposals')).toBeNull();
    expect(screen.queryByText(/Layout demo/)).toBeNull();

    expect(screen.getByRole('link', { name: /Contact your representatives/ }).getAttribute('href')).toBe('/politics/find-rep?issue=immigration');
    expect(screen.getByRole('link', { name: /Review the legislation/ }).getAttribute('href')).toBe('/issues/immigration#legislation');
    expect(screen.getByRole('link', { name: /Prepare to vote/ }).getAttribute('href')).toBe('/act?target_type=issue&target_id=immigration#act-option-vote');
    expect(vi.mocked(fetch).mock.calls.some(([input]) => String(input).includes('/discussions'))).toBe(false);
  });

  it('shows a comparable Census immigration series with exact annual values', async () => {
    mockIssueFetch({ evidence: [{
      key: 'agenda-immigration', title: 'Adults naming Immigration as a 2026 government priority',
      unit: 'percent of U.S. adults', geography: { type: 'country', id: 'US' }, source,
      observations: [{ date: '2025-12-08', value: 44, source_record_id: 'agenda-2026', source }],
    }] });
    renderIssue();

    await waitFor(() => expect(screen.getByRole('heading', { name: 'Immigration facts & trends' })).toBeTruthy());
    expect(screen.getByRole('heading', { name: 'Net international migration to the United States' })).toBeTruthy();
    expect(screen.getByText('376,026')).toBeTruthy();
    expect(screen.getByText('2,734,468')).toBeTruthy();
    expect(screen.getByText('1,262,202')).toBeTruthy();
    expect(screen.getByText('54% lower than 2024')).toBeTruthy();
    expect(screen.getByText('CBP + ICE federal funding')).toBeTruthy();
    expect(screen.getByText('$32.11B')).toBeTruthy();
    expect(screen.queryByText('44%')).toBeNull();
    expect(screen.getByRole('link', { name: /U.S. Census Bureau/ })).toBeTruthy();
    expect(screen.getByRole('link', { name: /Future Years Homeland Security Program/ })).toBeTruthy();
  });

  it('uses two verified annual series when a non-immigration topic provides them', async () => {
    const wageSource = { ...source, url: 'https://www.bls.gov/developers/', publisher: 'BLS wages' };
    const rentSource = { ...source, url: 'https://www.bls.gov/cpi/factsheets/owners-equivalent-rent-and-rent.htm', publisher: 'BLS rent' };
    mockIssueFetch({
      slug: 'housing-rent',
      title: 'Housing & Rent',
      summary: 'Housing costs and rents.',
      evidence: [{
        key: 'avg_wage', title: 'Average hourly earnings, total private', unit: 'USD per hour',
        geography: { type: 'country', id: 'US' }, source: wageSource,
        observations: [2021, 2022, 2023, 2024].map((year, index) => ({ date: `${year}-01-01`, value: [30.61, 32.26, 33.7, 35.06][index], source_record_id: `wage-${year}`, source: wageSource })),
      }, {
        key: 'rent_cpi', title: 'Rent of primary residence price index', unit: 'CPI index, Dec. 1982=100',
        geography: { type: 'country', id: 'US' }, source: rentSource,
        observations: [2021, 2022, 2023, 2024].map((year, index) => ({ date: `${year}-01-01`, value: [349.136, 370.2, 399.644, 420.061][index], source_record_id: `rent-${year}`, source: rentSource })),
      }],
    });
    renderIssue('/issues/housing-rent');

    await waitFor(() => expect(screen.getByRole('heading', { name: 'Housing & Rent facts & trends' })).toBeTruthy());
    expect(screen.getByRole('img', { name: /Average hourly earnings.*Rent of primary residence price index/ })).toBeTruthy();
    expect(screen.getByRole('region', { name: 'Rent of primary residence price index trend' })).toBeTruthy();
    expect(screen.getByRole('region', { name: 'Average hourly earnings, total private annual totals' })).toBeTruthy();
    expect(screen.getByRole('link', { name: /BLS wages/ })).toBeTruthy();
    expect(screen.getByRole('link', { name: /BLS rent/ })).toBeTruthy();
  });

  it('shows one video section, guides discussion through videos, and expands real items only', async () => {
    const videos = Array.from({ length: 8 }, (_, index) => ({
      video_id: `video-${index + 1}`, content_origin: index === 0 ? 'community' : 'reviewed',
      caption: `Immigration video ${index + 1}`, creator_label: 'Public broadcaster',
      delivery: { provider: 'youtube', provider_video_id: `youtube-${index + 1}`, poster_url: `/videos/${index + 1}.jpg` },
      issue: { slug: 'immigration', title: 'Immigration' },
    }));
    mockIssueFetch({ videos, videoTotal: 39 });
    renderIssue();

    const watch = await screen.findByRole('region', { name: 'Watch and discuss immigration' });
    expect(within(watch).getAllByRole('button', { name: /Watch and discuss:/ })).toHaveLength(6);
    expect(within(watch).getByText('Shared by a community member')).toBeTruthy();
    expect(within(watch).getAllByText('Reviewed source')).toHaveLength(5);
    fireEvent.click(within(watch).getByRole('button', { name: 'Show 2 more videos' }));
    expect(within(watch).getAllByRole('button', { name: /Watch and discuss:/ })).toHaveLength(8);
    expect(within(watch).getByText('Showing 8 recent videos from 39 connected to immigration.')).toBeTruthy();
  });

  it('opens related videos and comments without losing the issue page', async () => {
    const relatedVideos = Array.from({ length: 6 }, (_, index) => ({
      video_id: `immigration-related-${index + 1}`, content_origin: 'reviewed', caption: `Immigration related ${index + 1}`, creator_label: 'Public broadcaster',
      delivery: { mode: 'official_embed', provider: 'youtube', provider_video_id: `related-${index + 1}`, canonical_url: `https://www.youtube.com/watch?v=related-${index + 1}`, source_label: 'YouTube', poster_url: null, development_only: false },
      issue: { slug: 'immigration', title: 'Immigration' }, like_count: 0, discussion_count: 0,
    }));
    mockIssueFetch({ videos: [{
      video_id: 'immigration-video', content_origin: 'reviewed', caption: 'Immigration explained', creator_label: 'Public broadcaster',
      delivery: { mode: 'official_embed', provider: 'youtube', provider_video_id: 'abc123', canonical_url: 'https://www.youtube.com/watch?v=abc123', source_label: 'YouTube', poster_url: null, development_only: false },
      issue: { slug: 'immigration', title: 'Immigration' }, like_count: 4, discussion_count: 2,
    }, {
      video_id: 'immigration-follow-up', content_origin: 'reviewed', caption: 'Immigration follow-up', creator_label: 'Public broadcaster',
      delivery: { mode: 'official_embed', provider: 'youtube', provider_video_id: 'def456', canonical_url: 'https://www.youtube.com/watch?v=def456', source_label: 'YouTube', poster_url: null, development_only: false },
      issue: { slug: 'immigration', title: 'Immigration' }, like_count: 1, discussion_count: 3,
    }, ...relatedVideos] });
    renderIssue();

    const trigger = await screen.findByRole('button', { name: 'Watch and discuss: Immigration explained' });
    trigger.focus();
    fireEvent.click(trigger);
    const dialog = await screen.findByRole('dialog', { name: 'Immigration explained' });
    expect(within(dialog).getByText(/Watch without leaving this issue/)).toBeTruthy();
    expect(within(dialog).getByLabelText('Comments for Immigration explained')).toBeTruthy();
    expect(within(dialog).queryByText(/Scroll down to browse/)).toBeNull();
    expect(within(dialog).getByRole('link', { name: 'View Immigration video feed' }).getAttribute('href')).toBe('/videos/immigration-video?issue=immigration');
    expect(within(dialog).getByRole('textbox', { name: 'ZIP code for Immigration representatives' })).toBeTruthy();
    expect(within(dialog).getByRole('button', { name: 'Contact your reps about Immigration' })).toBeTruthy();
    expect(within(dialog).getAllByRole('button', { name: /Watch and discuss:/ })).toHaveLength(5);
    fireEvent.click(within(dialog).getByRole('button', { name: 'Show 2 more videos' }));
    expect(within(dialog).getAllByRole('button', { name: /Watch and discuss:/ })).toHaveLength(7);
    fireEvent.click(within(dialog).getByRole('button', { name: 'Show fewer videos' }));
    fireEvent.click(within(dialog).getByRole('button', { name: 'Watch and discuss: Immigration follow-up' }));
    const nextDialog = await screen.findByRole('dialog', { name: 'Immigration follow-up' });
    expect(within(nextDialog).getByLabelText('Comments for Immigration follow-up')).toBeTruthy();
    expect(within(nextDialog).getByRole('link', { name: 'View Immigration video feed' }).getAttribute('href')).toBe('/videos/immigration-follow-up?issue=immigration');
    fireEvent.click(within(nextDialog).getByRole('button', { name: 'Close video and return to Immigration agenda' }));
    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Immigration follow-up' })).toBeNull());
    expect(screen.getByRole('heading', { name: 'Immigration' })).toBeTruthy();
    await waitFor(() => expect(document.activeElement).toBe(trigger));
  });

  it('carries the ZIP from the video viewer into Find Your Rep', async () => {
    mockIssueFetch({ videos: [{
      video_id: 'immigration-video', content_origin: 'reviewed', caption: 'Immigration explained', creator_label: 'Public broadcaster',
      delivery: { mode: 'official_embed', provider: 'youtube', provider_video_id: 'abc123', canonical_url: 'https://www.youtube.com/watch?v=abc123', source_label: 'YouTube', poster_url: null, development_only: false },
      issue: { slug: 'immigration', title: 'Immigration' }, like_count: 0, discussion_count: 0,
    }] });
    renderIssue();

    fireEvent.click(await screen.findByRole('button', { name: 'Watch and discuss: Immigration explained' }));
    const dialog = await screen.findByRole('dialog', { name: 'Immigration explained' });
    fireEvent.change(within(dialog).getByRole('textbox', { name: 'ZIP code for Immigration representatives' }), { target: { value: '21136' } });
    fireEvent.click(within(dialog).getByRole('button', { name: 'Contact your reps about Immigration' }));

    expect((await screen.findByTestId('location')).textContent).toBe('/politics/find-rep?issue=immigration&zip=21136');
  });

  it('uses readable bill cards with relevance, latest action, and a predictable expansion', async () => {
    const bills = Array.from({ length: 5 }, (_, index) => ({
      bill_id: `hr${index + 1}-119`, congress: 119, bill_type: 'hr', bill_number: index + 1,
      title: `Immigration bill ${index + 1}`, phase: 'current', relevance_note: 'Connected through the official Immigration policy area.',
      latest_action_text: 'Referred to the House Committee on the Judiciary.', latest_action_date: '2026-10-15', source,
    }));
    mockIssueFetch({ bills, billTotal: 689 });
    renderIssue();

    await waitFor(() => expect(screen.getAllByRole('link', { name: /View bill/ })).toHaveLength(3));
    expect(screen.getAllByText('What this bill would do')).toHaveLength(3);
    expect(screen.getAllByText(/A trustworthy plain-language summary/)).toHaveLength(3);
    expect(screen.getAllByText('Status and official details')).toHaveLength(3);
    expect(screen.getAllByRole('button', { name: 'Contact your reps about this bill' })).toHaveLength(3);
    expect(screen.getByText('Showing 5 recent bills from 689 connected through the official Congress.gov policy area. Relevance is not an endorsement.')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Show 2 more bills' }));
    expect(screen.getAllByRole('link', { name: /View bill/ })).toHaveLength(5);
  });

  it('carries the selected bill and ZIP from any issue guide into Find Your Rep', async () => {
    mockIssueFetch({ bills: [{
      bill_id: 'hr1158-119', congress: 119, bill_type: 'hr', bill_number: 1158,
      title: 'Unaccompanied Children Protection and Accountability Act', phase: 'current',
      relevance_note: 'Connected through an official policy area.', source,
    }] });
    renderIssue('/issues/housing-rent');

    const zip = await screen.findByRole('textbox', { name: 'ZIP code for H.R. 1158' });
    fireEvent.change(zip, { target: { value: '21136' } });
    fireEvent.click(screen.getByRole('button', { name: 'Contact your reps about this bill' }));

    expect((await screen.findByTestId('location')).textContent).toBe('/politics/find-rep?issue=housing-rent&bill_id=hr1158-119&bill_number=H.R.+1158&bill_title=Unaccompanied+Children+Protection+and+Accountability+Act&zip=21136');
  });

  it('keeps the journey useful when supporting data is unavailable', async () => {
    vi.stubGlobal('fetch', vi.fn()
      .mockResolvedValueOnce({ ok: true, json: async () => ({ slug: 'immigration', title: 'Immigration', summary: 'Immigration policy.' }) })
      .mockRejectedValueOnce(new Error('network'))
      .mockRejectedValueOnce(new Error('network'))
      .mockRejectedValueOnce(new Error('network')));
    renderIssue();

    await waitFor(() => expect(screen.getByText('Sourced data is temporarily unavailable. You can still watch videos, review legislation, and act below.')).toBeTruthy());
    expect(screen.getByText('Videos are temporarily unavailable. You can still review legislation and take action below.')).toBeTruthy();
    expect(screen.getByText('Legislation is temporarily unavailable. You can still contact representatives or prepare to vote below.')).toBeTruthy();
    expect(screen.getByRole('link', { name: /Contact your representatives/ })).toBeTruthy();
  });

  it('shows algorithmically related current jobs for the feed topic', async () => {
    mockIssueFetch({ federalJobs: [{
      position_title: 'Immigration Services Officer',
      organization_name: 'U.S. Citizenship and Immigration Services',
      department_name: 'Department of Homeland Security',
      location: 'Multiple locations',
      schedule_type: 'Full-time',
      url: 'https://www.usajobs.gov/job/immigration',
    }], federalJobTotal: 7 });
    renderIssue('/issues/immigration');

    await waitFor(() => expect(screen.getByRole('heading', { name: 'Federal jobs related to Immigration' })).toBeTruthy());
    expect(screen.getByRole('heading', { name: 'Immigration Services Officer' })).toBeTruthy();
    expect(screen.getByText(/automatically matched to this feed topic/)).toBeTruthy();
    expect(vi.mocked(fetch).mock.calls.some(([input]) => String(input).includes('/issues/immigration/federal-jobs'))).toBe(true);
  });

  it('shows every current public USAJOBS opening on the general jobs topic', async () => {
    vi.stubGlobal('fetch', vi.fn()
      .mockResolvedValueOnce({ ok: true, json: async () => ({ slug: 'jobs-unemployment', title: 'Jobs & Unemployment', summary: 'Labor-market opportunity.' }) })
      .mockResolvedValueOnce({ ok: true, json: async () => ({ issue_slug: 'jobs-unemployment', series: [] }) })
      .mockResolvedValueOnce({ ok: true, json: async () => ({ issue_slug: 'jobs-unemployment', total: 0, bills: [] }) })
      .mockResolvedValueOnce({ ok: true, json: async () => ({ total: 0, videos: [] }) })
      .mockResolvedValueOnce({ ok: true, json: async () => ({ total: 100, jobs: [{ position_title: 'Program Analyst', organization_name: 'Department of Labor', department_name: 'Department of Labor', location: 'Washington, DC', schedule_type: 'Full-time', url: 'https://www.usajobs.gov/job/123' }], source }) }));
    renderIssue('/issues/jobs-unemployment');

    await waitFor(() => expect(screen.getByRole('heading', { name: 'Federal jobs now open' })).toBeTruthy());
    expect(screen.getByRole('heading', { name: 'Program Analyst' })).toBeTruthy();
    expect(screen.getByRole('link', { name: /View official listing/ }).getAttribute('href')).toBe('https://www.usajobs.gov/job/123');
  });
});


