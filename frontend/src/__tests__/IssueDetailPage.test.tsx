import { afterEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom';

import IssueDetailPage from '../pages/IssueDetailPage';

vi.mock('../contexts/AuthContext', () => ({ useAuth: () => ({ isAuthenticated: false, authedFetch: fetch }) }));

const source = { url: 'https://example.gov/source', publisher: 'Official source', retrieved_at: '2026-11-01T00:00:00Z' };
const moneySource = { url: 'https://www.dhs.gov/funding.pdf', publisher: 'U.S. Department of Homeland Security, FY 2021-2025 Future Years Homeland Security Program', retrieved_at: '2026-12-01T00:00:00Z' };
const defaultMoneySeries = {
  key: 'dhs-cbp-ice-budget-authority-2021-2025', title: 'CBP + ICE federal funding', unit: '$ billions',
  geography: { type: 'country', id: 'US' }, source: moneySource,
  context_note: 'Combined CBP and ICE federal budget authority reported by DHS.',
  observations: [2021, 2022, 2023, 2024, 2025].map((year, index) => ({ date: `${year}-09-30`, value: [28.63, 29.64, 30.44, 31.29, 32.11][index], source_record_id: `DHS-FY${year}`, source: moneySource })),
};

function LocationProbe() {
  const location = useLocation();
  return <p data-testid="location">{location.pathname}{location.search}</p>;
}

function renderIssue(path = '/issues/immigration') {
  vi.spyOn(window, 'scrollTo').mockImplementation(() => {});
  return render(<MemoryRouter initialEntries={[path]}><Routes><Route path="/issues/:slug" element={<IssueDetailPage />} /><Route path="*" element={<LocationProbe />} /></Routes></MemoryRouter>);
}

function mockIssueFetch({ evidence = [], moneySeries = defaultMoneySeries, bills = [], refreshedBills, videos = [], federalJobs = [], billTotal = bills.length, videoTotal = videos.length, federalJobTotal = federalJobs.length }: {
  evidence?: unknown[]; moneySeries?: unknown; bills?: unknown[]; refreshedBills?: unknown[]; videos?: unknown[]; federalJobs?: unknown[]; billTotal?: number; videoTotal?: number; federalJobTotal?: number;
} = {}) {
  let billRequestCount = 0;
  vi.stubGlobal('fetch', vi.fn().mockImplementation((input: string) => {
    const url = String(input);
    const isBillsRequest = url.includes('/bills');
    const billItems = isBillsRequest && billRequestCount++ > 0 ? (refreshedBills || bills) : bills;
    const payload = url.includes('/discussions/videos/') ? { items: [] }
      : url.includes('/evidence') ? { issue_slug: 'immigration', series: evidence }
      : url.includes('/money') ? { issue_slug: 'immigration', series: moneySeries }
      : isBillsRequest ? { issue_slug: 'immigration', total: billTotal, bills: billItems }
        : url.includes('/federal-jobs') ? { issue_slug: 'immigration', total: federalJobTotal, jobs: federalJobs, source }
          : url.includes('/videos') ? { total: videoTotal, videos }
            : { slug: 'immigration', title: 'Immigration', summary: 'Immigration, border policy, DACA, family separation, and ICE.' };
    return Promise.resolve({ ok: true, json: async () => payload });
  }));
}

describe('IssueDetailPage guided issue journey', () => {
  afterEach(() => { vi.restoreAllMocks(); vi.unstubAllGlobals(); });

  it('presents a simple four-step Immigration flow and distinct action destinations', async () => {
    mockIssueFetch();
    renderIssue();

    await waitFor(() => expect(screen.getByRole('heading', { name: 'Immigration' })).toBeTruthy());
    expect(screen.getByRole('main').className).toContain('modern-theme-page');
    expect(screen.getByRole('main').className).toContain('issue-detail-page');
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

    const contactAction = screen.getByRole('link', { name: /Contact your representatives/ });
    expect(contactAction.getAttribute('href')).toBe('/politics/find-rep?issue=immigration');
    expect(contactAction.className).toContain('bg-[var(--color-surface)]');
    expect(contactAction.className).toContain('text-[var(--color-text-1)]');
    expect(contactAction.className).not.toContain('from-[#edf7ff]');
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
    expect(screen.getAllByText('CBP + ICE federal funding')).toHaveLength(2);
    expect(screen.getByText('$32.11B')).toBeTruthy();
    expect(screen.queryByText('44%')).toBeNull();
    expect(screen.getByRole('link', { name: /U.S. Census Bureau/ })).toBeTruthy();
    expect(screen.getByRole('link', { name: /Future Years Homeland Security Program/ })).toBeTruthy();
  });

  it('fits evidence charts inside the mobile card without a horizontal scroller', async () => {
    mockIssueFetch();
    renderIssue();

    const chart = await screen.findByRole('img', { name: /Net international migration to the United States/ });
    expect(chart.className).toContain('min-w-0');
    expect(chart.querySelector('.overflow-x-auto')).toBeNull();
    expect(chart.querySelector('.min-w-\\[620px\\]')).toBeNull();
    expect(chart.querySelector('[style*="minmax(0, 1fr)"]')).toBeTruthy();
  });

  it('lands at the top for agenda links without a section hash', async () => {
    mockIssueFetch();
    renderIssue('/issues/economy');

    await waitFor(() => expect(screen.getByRole('heading', { name: 'Immigration' })).toBeTruthy());
    expect(window.scrollTo).toHaveBeenCalledWith({ top: 0, left: 0, behavior: 'auto' });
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
    const firstVideoCard = within(watch).getByRole('button', { name: 'Watch and discuss: Immigration video 1' });
    const firstVideoTitle = within(firstVideoCard).getByText('Immigration video 1');
    const firstVideoPreview = firstVideoCard.querySelector('img');
    const firstVideoAction = within(firstVideoCard).getByText('Watch and comment');
    expect(firstVideoPreview).toBeTruthy();
    expect(firstVideoTitle.compareDocumentPosition(firstVideoPreview!) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(firstVideoPreview!.compareDocumentPosition(firstVideoAction) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(firstVideoTitle.className).toContain('line-clamp-3');
    expect(firstVideoTitle.className).toContain('text-[var(--color-text-1)]');
    expect(firstVideoTitle.className).not.toContain('group-hover:text');
    expect(firstVideoPreview?.getAttribute('loading')).toBe('eager');
    expect(firstVideoPreview?.getAttribute('fetchpriority')).toBe('high');
    expect(firstVideoTitle.className).not.toContain(' block ');
    expect(firstVideoTitle.parentElement?.className).toContain('md:h-[12rem]');
    expect(firstVideoTitle.parentElement?.className).toContain('md:overflow-hidden');
    fireEvent.click(within(watch).getByRole('button', { name: 'Show 2 more videos' }));
    expect(within(watch).getAllByRole('button', { name: /Watch and discuss:/ })).toHaveLength(8);
    expect(within(watch).getByText('Showing 8 recent videos from 39 connected to immigration.')).toBeTruthy();
  });


  it('uses the cached Facebook poster instead of loading a live player in agenda cards', async () => {
    mockIssueFetch({ videos: [{
      video_id: 'community-701', content_origin: 'community', caption: 'Facebook video about Hemp & Cannabis', creator_label: 'Community member',
      delivery: {
        mode: 'official_embed', provider: 'facebook', provider_video_id: '1381393410775584',
        canonical_url: 'https://www.facebook.com/reel/1381393410775584',
        poster_url: '/videos/community/701/poster', source_label: 'Facebook', development_only: false,
      },
      issue: { slug: 'immigration', title: 'Immigration' },
    }] });
    renderIssue();

    const card = await screen.findByRole('button', { name: 'Watch and discuss: Facebook video about Hemp & Cannabis' });
    const poster = card.querySelector('img');
    expect(poster).toBeTruthy();
    expect(poster?.getAttribute('src')).toBe('/api/videos/community/701/poster');
    expect(poster?.getAttribute('loading')).toBe('eager');
    expect(card.querySelector('iframe')).toBeNull();
  });

  it('falls back to the Facebook preview when the cached poster is unavailable', async () => {
    mockIssueFetch({ videos: [{
      video_id: 'community-839', content_origin: 'community', caption: 'Facebook video about Food Quality', creator_label: 'Community member',
      delivery: {
        mode: 'official_embed', provider: 'facebook', provider_video_id: '2239507963262982',
        canonical_url: 'https://www.facebook.com/reel/2239507963262982',
        poster_url: '/videos/community/839/poster', source_label: 'Facebook', development_only: false,
      },
      issue: { slug: 'immigration', title: 'Immigration' },
    }] });
    renderIssue();

    const card = await screen.findByRole('button', { name: 'Watch and discuss: Facebook video about Food Quality' });
    const poster = card.querySelector('img');
    expect(poster).toBeTruthy();
    fireEvent.error(poster!);

    await waitFor(() => expect(card.querySelector('img')).toBeNull());
    expect(card.querySelector('iframe')?.getAttribute('src')).toBe(
      'https://www.facebook.com/plugins/video.php?href=https%3A%2F%2Fwww.facebook.com%2Freel%2F2239507963262982&show_text=false&autoplay=0&muted=1',
    );
  });

  it('opens related videos and comments without losing the issue page', async () => {
    const relatedVideos = Array.from({ length: 6 }, (_, index) => ({
      video_id: `immigration-related-${index + 1}`, content_origin: 'reviewed', caption: `Immigration related ${index + 1}`, creator_label: 'Public broadcaster',
      delivery: { mode: 'official_embed', provider: 'youtube', provider_video_id: `related-${index + 1}`, canonical_url: `https://www.youtube.com/watch?v=related-${index + 1}`, source_label: 'YouTube', poster_url: null, development_only: false },
      issue: { slug: 'immigration', title: 'Immigration' }, like_count: 0, discussion_count: 0,
    }));
    mockIssueFetch({ videos: [{
      video_id: 'immigration-video', content_origin: 'reviewed', caption: 'Immigration explained', creator_label: 'Public broadcaster',
      delivery: { mode: 'official_embed', provider: 'youtube', provider_video_id: 'abc123xyz12', canonical_url: 'https://www.youtube.com/watch?v=abc123xyz12', source_label: 'YouTube', poster_url: null, development_only: false },
      issue: { slug: 'immigration', title: 'Immigration' }, like_count: 4, discussion_count: 2,
    }, {
      video_id: 'immigration-follow-up', content_origin: 'reviewed', caption: 'Immigration follow-up', creator_label: 'Public broadcaster',
      delivery: { mode: 'official_embed', provider: 'youtube', provider_video_id: 'def456uvw34', canonical_url: 'https://www.youtube.com/watch?v=def456uvw34', source_label: 'YouTube', poster_url: null, development_only: false },
      issue: { slug: 'immigration', title: 'Immigration' }, like_count: 1, discussion_count: 3,
    }, ...relatedVideos] });
    renderIssue();

    const trigger = await screen.findByRole('button', { name: 'Watch and discuss: Immigration explained' });
    trigger.focus();
    fireEvent.click(trigger);
    const dialog = await screen.findByRole('dialog', { name: 'Immigration explained' });
    expect(dialog.className).toContain('h-[100dvh]');
    expect(dialog.className).toContain('grid-rows-1');
    expect(dialog.className).toContain('md:grid-rows-1');
    const videoFrame = within(dialog).getByTitle('Immigration explained');
    expect(videoFrame.parentElement?.className).toContain('aspect-video');
    expect(videoFrame.parentElement?.className).toContain('shrink-0');
    const comments = within(dialog).getByLabelText('Comments for Immigration explained');
    expect(comments.className).toContain('min-h-0');
    expect(comments.parentElement?.className).toContain('overflow-hidden');
    expect(within(comments).getByLabelText('Comment thread').className).toContain('min-h-0');
    const viewerHeader = dialog.querySelector('header');
    expect(viewerHeader && within(viewerHeader).getByText('Immigration')).toBeTruthy();
    expect(dialog.querySelector('#issue-video-title')?.className).toContain('sr-only');
    expect(within(dialog).getByLabelText('Comments for Immigration explained')).toBeTruthy();
    const commentsButton = within(dialog).getByRole('button', { name: 'Open 2 comments for Immigration explained' });
    fireEvent.click(commentsButton);
    const mobileComments = await screen.findByRole('dialog', { name: 'Comments for Immigration explained' });
    expect(mobileComments.className).toContain('h-[100dvh]');
    expect(within(mobileComments).getByLabelText('Comment thread')).toBeTruthy();
    fireEvent.click(within(mobileComments).getByRole('button', { name: 'Close comments' }));
    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Comments for Immigration explained' })).toBeNull());
    expect(within(dialog).queryByText(/Scroll down to browse/)).toBeNull();
    expect(within(dialog).getByRole('link', { name: 'View Immigration video feed' }).getAttribute('href')).toBe('/videos/immigration-video?issue=immigration');
    expect(within(dialog).getByRole('textbox', { name: 'ZIP code for Immigration representatives' })).toBeTruthy();
    expect(within(dialog).getByRole('button', { name: 'Contact your reps about Immigration' })).toBeTruthy();
    expect(within(dialog).getByRole('link', { name: 'View Immigration agenda' }).getAttribute('href')).toBe('/issues/immigration');
    expect(within(dialog).getByRole('link', { name: 'View Immigration jobs' }).getAttribute('href')).toBe('/jobs?topic=immigration');
    expect(within(dialog).getByRole('link', { name: 'Act on Immigration' }).getAttribute('href')).toBe('/act?topic=immigration&q=Immigration#act-option-petitions');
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
    expect(screen.getAllByText(/Preparing a plain-English summary/)).toHaveLength(3);
    expect(screen.queryByText('Bill at a glance')).toBeNull();
    expect(screen.getAllByText('Status and official details')).toHaveLength(3);
    expect(screen.getAllByRole('button', { name: 'Contact your reps about this bill' })).toHaveLength(3);
    expect(screen.getByText('Showing 5 recent bills from 689 connected through the official Congress.gov policy area. Relevance is not an endorsement.')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Show 2 more bills' }));
    expect(screen.getAllByRole('link', { name: /View bill/ })).toHaveLength(5);
  });

  it('replaces loading copy with the same useful summary shown on the bill page', async () => {
    const bill = {
      bill_id: 'hr11163-119', congress: 119, bill_type: 'hr', bill_number: 11163,
      title: 'MediKids Act', policy_area: 'Health', phase: 'current', status_bucket: 'in_committee',
      latest_action_text: 'Referred to the Committee on Energy and Commerce.', summary_source: 'unavailable', source,
    };
    mockIssueFetch({
      bills: [bill],
      refreshedBills: [{
        ...bill,
        summary_text: 'Makes all individuals under 26 automatically eligible for Medicaid.\nRequires states to auto-enroll eligible children.',
        summary_source: 'ai',
      }],
    });
    renderIssue('/issues/health-care-reform');

    await waitFor(() => expect(screen.getByText('Makes all individuals under 26 automatically eligible for Medicaid.')).toBeTruthy());
    expect(screen.getByText('Requires states to auto-enroll eligible children.')).toBeTruthy();
    expect(screen.getByText('Plain-English points generated from official bill text and metadata')).toBeTruthy();
    expect(screen.queryByText(/Policy area: Health/)).toBeNull();
    expect(screen.queryByText(/Preparing a plain-English summary/)).toBeNull();
    expect(screen.queryByText('Bill at a glance')).toBeNull();
    expect(window.scrollTo).toHaveBeenCalledTimes(1);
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
      locations: ['Los Angeles, California', 'New York, New York'],
      salary_min: '88520',
      salary_max: '137000',
      salary_frequency: 'Per Year',
      schedule_type: 'Full-time',
      appointment_type: 'Permanent',
      who_may_apply: 'The public',
      pay_plan: 'GS',
      grade_low: '12',
      grade_high: '13',
      promotion_potential: '13',
      end_date: '2026-12-18T00:00:00Z',
      telework_eligible: true,
      remote: false,
      openings: '4',
      travel_required: 'Occasional travel',
      security_clearance: 'Secret',
      drug_test_required: true,
      relocation_reimbursed: false,
      announcement_number: 'USCIS-2026-123',
      job_series: ['1801'],
      service_type: 'Competitive',
      position_status: 'Accepting applications',
      supervisory: false,
      job_summary: 'Help administer lawful immigration services.',
      major_duties: 'Review immigration benefit applications.\nInterview applicants.',
      qualifications: 'One year of specialized experience.',
      education: 'Education may not be substituted.',
      requirements: 'You must be a U.S. citizen.',
      key_requirements: ['Background investigation required.'],
      evaluations: 'Applicants are evaluated from their resume.',
      required_documents: 'Resume and supporting documents.',
      benefits: 'Federal employee benefits are available.',
      benefits_url: 'https://www.usajobs.gov/Help/working-in-government/benefits/',
      how_to_apply: 'Apply through USAJOBS.',
      what_to_expect_next: 'The agency will review your application.',
      other_information: '',
      apply_url: 'https://www.usajobs.gov/apply/immigration',
      url: 'https://www.usajobs.gov/job/immigration',
    }], federalJobTotal: 7 });
    renderIssue('/issues/immigration');

    await waitFor(() => expect(screen.getByRole('heading', { name: 'Federal jobs related to Immigration' })).toBeTruthy());
    expect(screen.getByRole('heading', { name: 'Immigration Services Officer' })).toBeTruthy();
    expect(screen.getByText(/automatically matched to this feed topic/)).toBeTruthy();
    const listingGuide = screen.getByText('How to read these listings').closest('details');
    expect(listingGuide).toBeTruthy();
    expect(listingGuide?.hasAttribute('open')).toBe(false);
    fireEvent.click(screen.getByText('How to read these listings'));
    expect(listingGuide?.hasAttribute('open')).toBe(true);
    expect(screen.getByText(/turn immigration policy into day-to-day public service/)).toBeTruthy();
    expect(screen.getByText(/does not mean every duty is solely about this topic/)).toBeTruthy();
    expect(screen.getByText('$88,520–$137,000 · Per Year')).toBeTruthy();
    expect(screen.getByText('Dec 18, 2026')).toBeTruthy();
    expect(screen.getByText('Permanent')).toBeTruthy();
    expect(screen.getByText('The public')).toBeTruthy();
    expect(screen.getByText('GS 12–13')).toBeTruthy();
    const secondaryFacts = screen.getByText('Work schedule').parentElement?.parentElement;
    expect(secondaryFacts?.className).toContain('hidden');
    expect(secondaryFacts?.className).toContain('sm:contents');
    expect(screen.getByText('Telework eligible')).toBeTruthy();
    expect(screen.getByText('4 openings')).toBeTruthy();
    expect(screen.getByText('View full job details')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'View full job details' }));
    expect(screen.getAllByText('Work schedule')).toHaveLength(2);
    expect(screen.getByRole('heading', { name: 'Quick plain-language highlights' })).toBeTruthy();
    const dutiesButton = screen.getByRole('button', { name: 'Major duties' });
    const documentsButton = screen.getByRole('button', { name: 'Required documents' });
    fireEvent.click(dutiesButton);
    expect(dutiesButton.getAttribute('aria-expanded')).toBe('true');
    expect(screen.getAllByText(/Review immigration benefit applications/).length).toBeGreaterThan(0);
    const formattedDuties = screen.getByLabelText('Major duties official text');
    expect(formattedDuties.querySelectorAll('p')).toHaveLength(2);
    expect(formattedDuties.querySelectorAll('span[aria-hidden="true"]')).toHaveLength(2);
    fireEvent.click(documentsButton);
    expect(dutiesButton.getAttribute('aria-expanded')).toBe('false');
    expect(documentsButton.getAttribute('aria-expanded')).toBe('true');
    expect(screen.getByText('Resume and supporting documents.')).toBeTruthy();
    expect(screen.getByRole('link', { name: /Apply on USAJOBS/ }).getAttribute('href')).toBe('https://www.usajobs.gov/apply/immigration');
    const jobList = screen.getByLabelText('Open federal job listings');
    expect(jobList.className).toContain('space-y-4');
    expect(jobList.className).not.toContain('overflow-x-auto');
    expect(jobList.querySelector('article')?.className).toContain('w-full');
    expect(vi.mocked(fetch).mock.calls.some(([input]) => String(input).includes('/issues/immigration/federal-jobs'))).toBe(true);
  });

  it('shows three jobs at a time and keeps only one job open', async () => {
    const jobs = Array.from({ length: 4 }, (_, index) => ({
      position_title: `Federal Job ${index + 1}`,
      organization_name: 'Federal Agency',
      department_name: 'Federal Department',
      location: 'Washington, DC',
      job_summary: `Summary for federal job ${index + 1}.`,
      major_duties: `Perform duty ${index + 1}.`,
      url: `https://www.usajobs.gov/job/${index + 1}`,
    }));
    mockIssueFetch({ federalJobs: jobs, federalJobTotal: 4 });
    renderIssue('/issues/immigration');

    await waitFor(() => expect(screen.getByRole('heading', { name: 'Federal Job 1' })).toBeTruthy());
    expect(screen.queryByRole('heading', { name: 'Federal Job 4' })).toBeNull();

    const [firstDetails, secondDetails] = screen.getAllByRole('button', { name: 'View full job details' });
    fireEvent.click(firstDetails);
    expect(firstDetails.getAttribute('aria-expanded')).toBe('true');
    fireEvent.click(secondDetails);
    expect(firstDetails.getAttribute('aria-expanded')).toBe('false');
    expect(secondDetails.getAttribute('aria-expanded')).toBe('true');

    fireEvent.click(screen.getByRole('button', { name: /Show 1 more job/ }));
    expect(screen.getByRole('heading', { name: 'Federal Job 4' })).toBeTruthy();
  });

  it('shows every current public USAJOBS opening on the general jobs topic', async () => {
    vi.stubGlobal('fetch', vi.fn()
      .mockResolvedValueOnce({ ok: true, json: async () => ({ slug: 'jobs-unemployment', title: 'Jobs & Unemployment', summary: 'Labor-market opportunity.' }) })
      .mockResolvedValueOnce({ ok: true, json: async () => ({ issue_slug: 'jobs-unemployment', series: [] }) })
      .mockResolvedValueOnce({ ok: true, json: async () => ({ issue_slug: 'jobs-unemployment', series: defaultMoneySeries }) })
      .mockResolvedValueOnce({ ok: true, json: async () => ({ issue_slug: 'jobs-unemployment', total: 0, bills: [] }) })
      .mockResolvedValueOnce({ ok: true, json: async () => ({ total: 0, videos: [] }) })
      .mockResolvedValueOnce({ ok: true, json: async () => ({ total: 100, jobs: [{ position_title: 'Program Analyst', organization_name: 'Department of Labor', department_name: 'Department of Labor', location: 'Washington, DC', schedule_type: 'Full-time', url: 'https://www.usajobs.gov/job/123' }], source }) }));
    renderIssue('/issues/jobs-unemployment');

    await waitFor(() => expect(screen.getByRole('heading', { name: 'Federal jobs now open' })).toBeTruthy());
    expect(screen.getByRole('heading', { name: 'Program Analyst' })).toBeTruthy();
    expect(screen.getByRole('link', { name: /View official listing/ }).getAttribute('href')).toBe('https://www.usajobs.gov/job/123');
  });
});



