import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import ForecastQuestionPage from '../pages/ForecastQuestionPage';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';

import { interleaveOfficialUpdates, type GovernmentFeedEvent } from '../api/governmentFeed';
import OfficialFeedCard from '../components/OfficialFeedCard';

const forecastApi = vi.hoisted(() => ({
  fetchExternalForecastById: vi.fn(),
  setExternalForecast: vi.fn(),
  fetchForecastById: vi.fn(),
  setForecastById: vi.fn(),
}));

vi.mock('../components/SectorHeader', () => ({ PoliticsSectorHeader: () => null }));
vi.mock('../api/civic', () => forecastApi);

vi.mock('../contexts/AuthContext', () => ({
  useAuth: () => ({ isAuthenticated: false }),
}));

const event: GovernmentFeedEvent = {
  id: 'bill-action:44',
  event_type: 'bill_passed_house',
  label: 'Passed the House',
  headline: 'H.R. 2041: Housing Supply Act',
  summary: 'Passed House by recorded vote.',
  occurred_at: '2026-12-10T00:00:00Z',
  importance: 82,
  bill_id: 'hr2041-119',
  bill_display: 'H.R. 2041',
  bill_title: 'Housing Supply Act',
  bill_summary: 'Creates grants for cities that approve more affordable housing. Prioritizes projects near public transportation and employment centers. Requires public reports explaining how grant money was spent.',
  bill_current_status: 'Passed the House',
  bill_next_step: 'The Senate must consider and agree to the measure next.',
  bill_latest_action: 'Passed House by recorded vote.',
  bill_latest_action_date: '2026-12-10T00:00:00Z',
  person: null,
  issue: { slug: 'housing-rent', title: 'Housing & Rent' },
  source_label: 'Congress.gov',
  source_url: 'https://www.congress.gov/bill/119th-congress/house-bill/2041',
};

describe('OfficialFeedCard', () => {
  it.each([
    ['wethepeople', '/api/feed/government/bill-action%3A44/preview'],
    ['politicsgram', 'https://politicsgram.com/share/government/bill-action%3A44'],
  ])('shares a permanent %s preview for the exact system update', async (site, expectedUrl) => {
    vi.stubEnv('VITE_SITE_IDENTITY', site);
    try {
      render(<MemoryRouter><OfficialFeedCard item={event} topics={[event.issue!]} /></MemoryRouter>);
      fireEvent.click(screen.getByRole('button', { name: 'Share this official update' }));
      const facebook = screen.getByRole('link', { name: 'Facebook' }) as HTMLAnchorElement;
      expect(new URL(facebook.href).searchParams.get('u')).toBe(new URL(expectedUrl, window.location.origin).href);
      const telegram = screen.getByRole('link', { name: 'Telegram' }) as HTMLAnchorElement;
      expect(new URL(telegram.href).searchParams.get('text')).toBe(event.summary);
    } finally {
      vi.unstubAllEnvs();
    }
  });

  it('uses graphite and gold tokens for decorative visuals and feed actions', () => {
    render(<MemoryRouter><OfficialFeedCard item={event} topics={[event.issue!]} /></MemoryRouter>);

    const sourceLink = screen.getByRole('link', { name: 'Congress.gov' });
    expect(sourceLink.className).toContain('bg-[var(--color-bg)]');

    const shareButton = screen.getByRole('button', { name: 'Share this official update' });
    expect(shareButton.className).toContain('bg-[var(--color-bg)]');
    expect(shareButton.className).toContain('focus-visible:ring-[var(--color-accent)]');

    fireEvent.click(screen.getByRole('button', { name: 'View more' }));
    const issueVisual = screen.getByRole('img', { name: 'Related visual for Housing & Rent' });
    expect(issueVisual.getAttribute('style')).toContain('var(--color-surface-2)');
    expect(issueVisual.getAttribute('style')).toContain('var(--color-accent)');
  });

  it('matches the current feed card and clearly identifies official sourcing', () => {
    const { container } = render(<MemoryRouter><OfficialFeedCard item={event} topics={[event.issue!]} /></MemoryRouter>);
    const card = container.querySelector('[data-official-event-id="bill-action:44"]');
    expect(card?.className).toContain('rounded-xl');
    expect(card?.className).toContain('max-w-full');
    expect(card?.className).toContain('bg-[var(--color-surface)]');
    expect(screen.getByText('Official congressional update · Dec 10, 2026')).toBeTruthy();
    expect(screen.getByText('Passed the House')).toBeTruthy();
    expect(screen.getByRole('link', { name: 'View bill' }).getAttribute('href')).toBe('/politics/bill/hr2041-119');
    expect(screen.getByRole('link', { name: 'Congress.gov' }).getAttribute('href')).toBe(event.source_url);
    expect(screen.getByRole('button', { name: 'Share this official update' })).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Choose feed type from Legislation' })).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Choose feed topic from Housing & Rent' })).toBeTruthy();
    const agendaLink = screen.getByRole('link', { name: 'View Housing & Rent agenda' });
    expect(agendaLink.getAttribute('href')).toBe('/issues/housing-rent');
    expect(agendaLink.className).toContain('min-h-12');
    expect(agendaLink.className).toContain('sm:min-h-16');
    expect(agendaLink.className).toContain('border-white/10');
    const jobsLink = screen.getByRole('link', { name: 'View Housing & Rent jobs' });
    expect(jobsLink.getAttribute('href')).toBe('/issues/housing-rent#federal-jobs');
    expect(jobsLink.className).toContain('min-h-12');
    const actLink = screen.getByRole('link', { name: 'Act on Housing & Rent' });
    expect(actLink.getAttribute('href')).toBe('/act?topic=housing-rent&q=Housing+%26+Rent#act-option-petitions');
    expect(actLink.className).toContain('min-h-12');
    expect(actLink.className).toContain('sm:min-h-16');
    expect(actLink.className).toContain('border-[#F5B800]/45');
    expect(actLink.className).toContain('bg-[#F5B800]/[0.04]');
    expect(actLink.className).toContain('text-[#F8C21A]');
    expect(actLink.className).toContain('hover:bg-[#F5B800]');
    expect(actLink.className.split(' ')).not.toContain('bg-[#F5B800]');
    expect(screen.getByRole('button', { name: 'Like official update, 0 likes' })).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Dislike official update, 0 dislikes' })).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Comments, 0' })).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Save official update' })).toBeTruthy();
    expect(screen.getByRole('heading', { name: 'Official update' })).toBeTruthy();
    expect(screen.queryByRole('heading', { name: 'What this bill does' })).toBeNull();
    expect(screen.queryByRole('img', { name: 'Related visual for Housing & Rent' })).toBeNull();
    expect(screen.queryByRole('heading', { name: 'What is next for this bill?' })).toBeNull();
    const details = screen.getByRole('button', { name: 'View more' });
    expect(details.getAttribute('aria-expanded')).toBe('false');
    fireEvent.click(details);
    expect(screen.getByRole('img', { name: 'Related visual for Housing & Rent' })).toBeTruthy();
    expect(screen.getByRole('heading', { name: 'What this bill does' })).toBeTruthy();
    expect(screen.getByRole('heading', { name: 'What is next for this bill?' })).toBeTruthy();
    expect(screen.getByText('The Senate must consider and agree to the measure next.')).toBeTruthy();
    const followLink = screen.getByRole('link', { name: 'Sign in to follow' });
    expect(followLink.getAttribute('href')).toContain('/login?next=');
    expect(followLink.closest('[data-official-card-top-actions]')).toBeTruthy();
    expect(screen.getByRole('list', { name: 'What this bill does' }).querySelectorAll('li')).toHaveLength(3);
    expect(screen.getByText('Prioritizes projects near public transportation and employment centers.')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'View less' }));
    expect(screen.queryByRole('heading', { name: 'What this bill does' })).toBeNull();
    expect(screen.getByRole('heading', { name: 'Official update' })).toBeTruthy();
  });

  it('attaches a related member photo when the event includes one', () => {
    const memberEvent: GovernmentFeedEvent = {
      ...event,
      id: 'member-action:9',
      event_type: 'member_sponsored',
      person: {
        person_id: 'test-representative',
        display_name: 'Test Representative',
        party: 'I',
        state: 'MD',
        chamber: 'house',
        photo_url: 'https://example.com/test-representative.jpg',
      },
    };

    render(<MemoryRouter><OfficialFeedCard item={memberEvent} topics={[event.issue!]} /></MemoryRouter>);
    fireEvent.click(screen.getByRole('button', { name: 'View more' }));
    const photo = screen.getByRole('img', { name: 'Test Representative' });
    expect(photo.getAttribute('src')).toBe(memberEvent.person?.photo_url);
    expect(screen.getByText('Related member')).toBeTruthy();
    expect(screen.getAllByText('Independent · Maryland · U.S. House Representative').length).toBeGreaterThanOrEqual(1);
    expect(screen.getByRole('link', { name: 'Sign in to follow' }).closest('[data-official-card-top-actions]')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Contact office' }).closest('[data-official-card-top-actions]')).toBeTruthy();
  });

  it('constrains official-card actions and long copy to the mobile viewport', () => {
    const memberEvent: GovernmentFeedEvent = {
      ...event,
      id: 'member-action:mobile-width',
      label: 'Member sponsored a bill with a long status label',
      headline: 'Tim Sheehy sponsored S. 5736 with an exceptionally long title that must wrap on narrow screens',
      person: {
        person_id: 'mobile-width-representative',
        display_name: 'Mobile Width Representative',
        party: 'I',
        state: 'MD',
        chamber: 'house',
        photo_url: null,
      },
    };

    const { container } = render(<MemoryRouter><OfficialFeedCard item={memberEvent} topics={[event.issue!]} /></MemoryRouter>);
    const card = container.querySelector('[data-official-event-id="member-action:mobile-width"]');
    const topActions = container.querySelector('[data-official-card-top-actions]');
    expect(card?.className).toContain('max-w-full');
    expect(topActions?.className).toContain('min-w-0');
    expect(topActions?.className).toContain('overflow-hidden');
    expect(screen.getByTitle(memberEvent.label).className).toContain('truncate');
    const headline = screen.getByRole('heading', { name: memberEvent.headline });
    expect(headline.className).toContain('[overflow-wrap:anywhere]');
    expect(headline.className).toContain('line-clamp-3');
    fireEvent.click(screen.getByRole('button', { name: 'View more' }));
    expect(headline.className).not.toContain('line-clamp-3');
  });

  it.each([
    ['major_insider_trade', 'SEC Form 4 filing', 'U.S. Securities and Exchange Commission'],
    ['consumer_complaint_spike', 'CFPB Consumer Complaint Database', 'Consumer Financial Protection Bureau'],
    ['major_court_event', 'U.S. Supreme Court court record', 'U.S. Supreme Court'],
    ['health_safety_alert', 'FDA adverse-event reports', 'U.S. Food and Drug Administration'],
  ] as const)('attributes %s to the correct agency and accountability feed', (eventType, sourceLabel, authority) => {
    const signal = { ...event, event_type: eventType, source_label: sourceLabel, bill_id: null, bill_display: null, bill_summary: null, person: null };
    render(<MemoryRouter><OfficialFeedCard item={signal} topics={[event.issue!]} /></MemoryRouter>);
    expect(screen.getByRole('button', { name: 'Choose feed type from Accountability' })).toBeTruthy();
    expect(screen.getByText(authority)).toBeTruthy();
    expect(screen.getByRole('link', { name: sourceLabel })).toBeTruthy();
    expect(screen.queryByText('United States Congress')).toBeNull();
  });

  it('falls back to the issue visual when a member photo cannot load', () => {
    const memberEvent: GovernmentFeedEvent = {
      ...event,
      person: {
        person_id: 'test-representative',
        display_name: 'Test Representative',
        party: 'I',
        state: 'MD',
        chamber: 'house',
        photo_url: 'https://example.com/missing.jpg',
      },
    };

    render(<MemoryRouter><OfficialFeedCard item={memberEvent} topics={[event.issue!]} /></MemoryRouter>);
    fireEvent.click(screen.getByRole('button', { name: 'View more' }));
    fireEvent.error(screen.getByRole('img', { name: 'Test Representative' }));
    expect(screen.getByRole('img', { name: 'Related visual for Housing & Rent' })).toBeTruthy();
  });

  it('always shows a working topic dropdown for unclassified official records', () => {
    render(<MemoryRouter><OfficialFeedCard item={{ ...event, issue: null }} topics={[event.issue!]} /></MemoryRouter>);
    const picker = screen.getByRole('button', { name: 'Choose feed topic from Legislation' });
    expect(picker).toBeTruthy();
    fireEvent.click(picker);
    expect(screen.getByRole('option', { name: 'Watch only Legislation' })).toBeTruthy();
    expect(screen.getByRole('option', { name: 'All topics' })).toBeTruthy();
  });

  it('keeps legislation and votes in a separate feed-type dropdown', () => {
    render(<MemoryRouter><OfficialFeedCard item={event} topics={[event.issue!]} /></MemoryRouter>);
    fireEvent.click(screen.getByRole('button', { name: 'Choose feed type from Legislation' }));
    expect(screen.getByRole('option', { name: 'All' })).toBeTruthy();
    expect(screen.getByRole('option', { name: 'Legislation' })).toBeTruthy();
    expect(screen.getByRole('option', { name: 'Votes' })).toBeTruthy();
    expect(screen.getByRole('option', { name: 'All Money & Influence' })).toBeTruthy();
    expect(screen.getByRole('option', { name: 'All Accountability' })).toBeTruthy();
  });

  it('groups a donor batch behind one card with view-all recipients', () => {
    const donationEvent: GovernmentFeedEvent = {
      ...event,
      id: `donation-batch:${'a'.repeat(64)}`,
      event_type: 'donation_batch',
      label: 'PAC contribution report',
      headline: 'Example Defense PAC reported $25,000 across 4 recipients',
      summary: 'Federal Election Commission records show $25,000 across four tracked recipients.',
      bill_id: null,
      bill_display: null,
      bill_title: null,
      bill_summary: null,
      bill_current_status: null,
      bill_next_step: null,
      bill_latest_action: null,
      bill_latest_action_date: null,
      money_amount: 25000,
      money_entity_name: 'Example Defense PAC',
      money_recipient_count: 4,
      money_recipients: [
        { person_id: 'rep-one', display_name: 'Representative One', party: 'D', state: 'MD', chamber: 'house', photo_url: null, amount: 10000 },
        { person_id: 'rep-two', display_name: 'Representative Two', party: 'R', state: 'VA', chamber: 'house', photo_url: null, amount: 5000 },
        { person_id: 'rep-three', display_name: 'Representative Three', party: 'I', state: 'ME', chamber: 'senate', photo_url: null, amount: 5000 },
        { person_id: 'rep-four', display_name: 'Representative Four', party: 'R', state: 'OH', chamber: 'senate', photo_url: null, amount: 5000 },
      ],
      money_committee_name: 'Example Defense PAC',
      money_cycle: '2026',
      entity_type: 'defense',
      entity_id: 'example-defense',
      person: null,
      issue: { slug: 'wars', title: 'Wars' },
      source_label: 'FEC filing',
      source_url: 'https://www.fec.gov/data/disbursements/?committee_id=C00999999',
    };

    render(<MemoryRouter><OfficialFeedCard item={donationEvent} topics={[donationEvent.issue!]} /></MemoryRouter>);
    fireEvent.click(screen.getByRole('button', { name: 'View more' }));
    expect(screen.getByRole('button', { name: 'Choose feed type from Money & Influence' })).toBeTruthy();
    expect(screen.getByRole('heading', { name: 'FEC contribution report' })).toBeTruthy();
    expect(screen.getByText('$25,000')).toBeTruthy();
    expect(screen.getByText('Representative One')).toBeTruthy();
    expect(screen.queryByText('Representative Four')).toBeNull();
    expect(screen.getByText(/does not by itself prove influence or wrongdoing/i)).toBeTruthy();
    expect(screen.queryByRole('heading', { name: 'What the filing shows' })).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'View all 4 recipients' }));
    expect(screen.getByText('Representative Four')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Show fewer recipients' }).getAttribute('aria-expanded')).toBe('true');
    expect(screen.getByRole('link', { name: 'FEC filing' }).getAttribute('href')).toBe(donationEvent.source_url);
  });

  it('renders one roll-call card with every representative behind view all votes', () => {
    const rollCallEvent: GovernmentFeedEvent = {
      ...event,
      id: 'roll-call:119:2:house:355',
      event_type: 'roll_call_vote',
      label: 'House roll call',
      headline: 'House roll call on H.R. 2041: Passed',
      source_label: 'Official roll call',
      person: null,
      vote_question: 'On Passage',
      vote_result: 'Passed',
      vote_chamber: 'house',
      vote_congress: 119,
      vote_session: 2,
      vote_roll_number: 355,
      vote_yea_count: 217,
      vote_nay_count: 210,
      vote_present_count: 0,
      vote_not_voting_count: 8,
      vote_members: [
        { person_id: 'vote-one', display_name: 'Vote One', party: 'D', state: 'MD', chamber: 'house', photo_url: null, position: 'Yea' },
        { person_id: 'vote-two', display_name: 'Vote Two', party: 'R', state: 'VA', chamber: 'house', photo_url: null, position: 'Nay' },
        { person_id: 'vote-three', display_name: 'Vote Three', party: 'I', state: 'ME', chamber: 'house', photo_url: null, position: 'Present' },
        { person_id: 'vote-four', display_name: 'Vote Four', party: 'R', state: 'OH', chamber: 'house', photo_url: null, position: 'Not Voting' },
      ],
      bill_summary: null,
      bill_current_status: null,
      bill_next_step: null,
      bill_latest_action: null,
      bill_latest_action_date: null,
    };

    render(<MemoryRouter><OfficialFeedCard item={rollCallEvent} topics={[event.issue!]} /></MemoryRouter>);
    expect(screen.getByRole('button', { name: 'Choose feed type from Votes' })).toBeTruthy();
    expect(screen.getByText('Vote One')).toBeTruthy();
    expect(screen.queryByText('Vote Four')).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'View all 4 votes' }));
    expect(screen.getByText('Vote Four')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Show fewer votes' }).getAttribute('aria-expanded')).toBe('true');
    expect(screen.getByRole('link', { name: 'Official roll call' })).toBeTruthy();
  });

  it('renders a compact official recall card in the accountability feed', () => {
    const recallEvent: GovernmentFeedEvent = {
      ...event,
      id: `recall:nhtsa:${'c'.repeat(64)}`,
      event_type: 'product_recall',
      label: 'Vehicle recall',
      headline: 'Example Motors recall affects 2026 Example Roadster',
      summary: 'NHTSA records show Example Motors reported a vehicle recall.',
      occurred_at: '2026-12-11T00:00:00Z',
      bill_id: null,
      bill_display: null,
      bill_title: null,
      bill_summary: null,
      bill_current_status: null,
      bill_next_step: null,
      bill_latest_action: null,
      bill_latest_action_date: null,
      person: null,
      issue: { slug: 'economy', title: 'Economy' },
      entity_type: 'transportation',
      entity_id: 'example-motors',
      recall_agency: 'NHTSA',
      recall_number: '26V999000',
      recall_component: 'AIR BAGS',
      recall_product: '2026 Example Roadster',
      recall_reason: 'The air bag may not deploy.',
      recall_consequence: 'Increased injury risk.',
      recall_remedy: 'Dealers will replace the part.',
      accountability_entity_name: 'Example Motors',
      accountability_path: '/transportation/example-motors',
      source_label: 'NHTSA recall database',
      source_url: 'https://www.nhtsa.gov/recalls?nhtsaId=26V999000',
    };

    render(<MemoryRouter><OfficialFeedCard item={recallEvent} topics={[recallEvent.issue!]} /></MemoryRouter>);
    expect(screen.getByRole('button', { name: 'Choose feed type from Accountability' })).toBeTruthy();
    expect(screen.getByRole('heading', { name: 'Official recall record' })).toBeTruthy();
    expect(screen.getByText('26V999000')).toBeTruthy();
    expect(screen.getByText('AIR BAGS')).toBeTruthy();
    expect(screen.getByText(/2026 Example Roadster/, { selector: 'p' })).toBeTruthy();
    expect(screen.queryByText('What happened:')).toBeNull();
    expect(screen.queryByText('Risk:')).toBeNull();
    expect(screen.queryByText('Remedy:')).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'View more' }));
    expect(screen.getByText(/The air bag may not deploy/)).toBeTruthy();
    expect(screen.getByText(/Increased injury risk/)).toBeTruthy();
    expect(screen.getByText(/Dealers will replace the part/)).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'View less' }));
    expect(screen.queryByText('What happened:')).toBeNull();
    expect(screen.queryByRole('heading', { name: 'Official update' })).toBeNull();
    const companyLink = screen.getByRole('link', { name: 'View company record' });
    expect(companyLink.getAttribute('href')).toBe('/transportation/example-motors');
    expect(companyLink.closest('[data-official-card-links]')?.className).toContain('grid-cols-3');
    expect(screen.getByRole('link', { name: 'NHTSA recall database' }).getAttribute('href')).toBe(recallEvent.source_url);
  });

  it('renders a source-detailed sanctions card with representative actions', () => {
    const sanctionEvent: GovernmentFeedEvent = {
      ...event,
      id: `sanction:politics:phase5-member:${'f'.repeat(64)}`,
      event_type: 'sanctions_match',
      label: 'SDN',
      headline: 'Phase Five Member appears on an official sanctions list',
      summary: 'The Treasury record identifies the member on an official sanctions list.',
      occurred_at: '2026-12-13T00:00:00Z',
      bill_id: null,
      bill_display: null,
      bill_title: null,
      bill_summary: null,
      bill_current_status: null,
      bill_next_step: null,
      bill_latest_action: null,
      bill_latest_action_date: null,
      person: {
        person_id: 'phase5-member',
        display_name: 'Phase Five Member',
        party: 'I',
        state: 'MD',
        chamber: 'house',
        photo_url: null,
      },
      issue: { slug: 'government-reform', title: 'Government Reform' },
      entity_type: 'politics',
      entity_id: 'phase5-member',
      sanction_authority: 'U.S. Treasury OFAC',
      sanction_status: 'SDN',
      sanction_programs: 'GLOMAG',
      sanction_record_name: 'PHASE FIVE MEMBER',
      sanction_checked_at: '2026-12-13T00:00:00Z',
      accountability_entity_name: 'Phase Five Member',
      accountability_path: null,
      source_label: 'U.S. Treasury OFAC record',
      source_url: 'https://sanctionssearch.ofac.treas.gov/Details.aspx?id=12345',
    };

    render(<MemoryRouter><OfficialFeedCard item={sanctionEvent} topics={[sanctionEvent.issue!]} /></MemoryRouter>);
    expect(screen.getByRole('link', { name: 'View Government Corruption & Fraud agenda' }).getAttribute('href')).toBe('/issues/government-corruption');
    expect(screen.getByRole('link', { name: 'View Government Corruption & Fraud jobs' }).getAttribute('href')).toBe('/issues/government-corruption#federal-jobs');
    expect(screen.getByRole('link', { name: 'Act on Government Corruption & Fraud' }).getAttribute('href')).toBe('/act?topic=government-corruption&q=Government+Corruption+%26+Fraud#act-option-petitions');
    fireEvent.click(screen.getByRole('button', { name: 'View more' }));
    expect(screen.getByRole('button', { name: 'Choose feed type from Accountability' })).toBeTruthy();
    expect(screen.getByRole('heading', { name: 'Official sanctions record' })).toBeTruthy();
    expect(screen.getByText('GLOMAG')).toBeTruthy();
    expect(screen.getByText('PHASE FIVE MEMBER')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Contact office' })).toBeTruthy();
    expect(screen.getByRole('link', { name: 'Sign in to follow' })).toBeTruthy();
    expect(screen.getByRole('link', { name: 'U.S. Treasury OFAC record' })).toBeTruthy();
  });

  it('groups an issuer day of material SEC filings behind one accountability card', () => {
    const secEvent: GovernmentFeedEvent = {
      ...event,
      id: `sec-filings:${'a'.repeat(64)}`,
      event_type: 'sec_filing_batch',
      label: '4 SEC filings',
      headline: 'Example Bank filed 10-K, 8-K, 10-Q and 1 more with the SEC',
      summary: 'SEC EDGAR records show Example Bank filed public disclosures.',
      occurred_at: '2026-12-12T00:00:00Z',
      bill_id: null,
      bill_display: null,
      bill_title: null,
      bill_summary: null,
      bill_current_status: null,
      bill_next_step: null,
      bill_latest_action: null,
      bill_latest_action_date: null,
      person: null,
      issue: { slug: 'economy', title: 'Economy' },
      entity_type: 'finance',
      entity_id: 'example-bank',
      sec_filing_date: '2026-12-12',
      sec_filing_count: 4,
      sec_form_types: ['10-K', '8-K', '10-Q', 'DEF 14A'],
      sec_filings: [
        { accession_number: '0001-26-000001', form_type: '10-K', description: 'Annual report', filing_url: 'https://www.sec.gov/Archives/10-k' },
        { accession_number: '0001-26-000002', form_type: '8-K', description: 'Current report', filing_url: 'https://www.sec.gov/Archives/8-k' },
        { accession_number: '0001-26-000003', form_type: '10-Q', description: 'Quarterly report', filing_url: 'https://www.sec.gov/Archives/10-q' },
        { accession_number: '0001-26-000004', form_type: 'DEF 14A', description: 'Proxy statement', filing_url: 'https://www.sec.gov/Archives/proxy' },
      ],
      accountability_entity_name: 'Example Bank',
      accountability_path: '/finance/example-bank',
      source_label: 'SEC EDGAR filings',
      source_url: 'https://www.sec.gov/Archives/10-k',
    };

    render(<MemoryRouter><OfficialFeedCard item={secEvent} topics={[secEvent.issue!]} /></MemoryRouter>);
    fireEvent.click(screen.getByRole('button', { name: 'View more' }));
    expect(screen.getByRole('button', { name: 'Choose feed type from Accountability' })).toBeTruthy();
    expect(screen.getByRole('heading', { name: 'SEC EDGAR disclosure' })).toBeTruthy();
    expect(screen.getByText('Annual report')).toBeTruthy();
    expect(screen.queryByText('Proxy statement')).toBeNull();
    expect(screen.getByText(/does not by itself establish wrongdoing/i)).toBeTruthy();
    expect(screen.getByRole('link', { name: 'View company record' }).getAttribute('href')).toBe('/finance/example-bank');
    fireEvent.click(screen.getByRole('button', { name: 'View all 4 filings' }));
    expect(screen.getByText('Proxy statement')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Show fewer filings' }).getAttribute('aria-expanded')).toBe('true');
  });

  it('groups EPA facilities behind one material emissions card', () => {
    const emissionsEvent: GovernmentFeedEvent = {
      ...event,
      id: `emissions:${'b'.repeat(64)}`,
      event_type: 'emissions_report',
      label: 'EPA emissions report',
      headline: "Example Energy's reported greenhouse gas emissions increased 25.0% in 2023",
      summary: 'EPA records show a material year-over-year change.',
      occurred_at: '2026-12-13T00:00:00Z',
      bill_id: null,
      bill_display: null,
      bill_title: null,
      bill_summary: null,
      person: null,
      issue: { slug: 'climate-environment', title: 'Climate & Environment' },
      entity_type: 'energy',
      entity_id: 'example-energy',
      emission_reporting_year: 2023,
      emission_total_co2e: 2_500_000,
      emission_previous_year: 2022,
      emission_previous_total_co2e: 2_000_000,
      emission_yoy_change: 500_000,
      emission_yoy_change_pct: 0.25,
      emission_direction: 'increased',
      emission_facility_count: 4,
      emission_facilities: [1, 2, 3, 4].map((id) => ({ facility_id: String(id), facility_name: `Facility ${id}`, state: 'TX', total_co2e: 625_000, source_url: `https://ghgdata.epa.gov/facility/${id}` })),
      accountability_entity_name: 'Example Energy',
      accountability_path: '/energy/example-energy',
      source_label: 'EPA GHGRP record',
      source_url: 'https://ghgdata.epa.gov/facility/1',
    };

    render(<MemoryRouter><OfficialFeedCard item={emissionsEvent} topics={[emissionsEvent.issue!]} /></MemoryRouter>);
    fireEvent.click(screen.getByRole('button', { name: 'View more' }));
    expect(screen.getByRole('heading', { name: 'EPA greenhouse gas report' })).toBeTruthy();
    expect(screen.getByText('2,500,000 tCO2e')).toBeTruthy();
    expect(screen.getByText('increased 25.0%')).toBeTruthy();
    expect(screen.getByText('Facility 1')).toBeTruthy();
    expect(screen.queryByText('Facility 4')).toBeNull();
    expect(screen.getByText(/not ownership-adjusted/i)).toBeTruthy();
    expect(screen.getByRole('link', { name: 'View company record' }).getAttribute('href')).toBe('/energy/example-energy');
    fireEvent.click(screen.getByRole('button', { name: 'View all 4 facilities' }));
    expect(screen.getByText('Facility 4')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Show fewer facilities' }).getAttribute('aria-expanded')).toBe('true');
  });

  it('groups DOJ FARA principals behind one disclosure card', () => {
    const faraEvent: GovernmentFeedEvent = {
      ...event,
      id: `fara:${'c'.repeat(64)}`,
      event_type: 'fara_registration_batch',
      label: 'FARA registration',
      headline: 'Example Public Affairs registered to represent 4 foreign principals under FARA',
      summary: 'DOJ FARA records list a public disclosure registration.',
      occurred_at: '2026-12-12T00:00:00Z',
      bill_id: null,
      bill_display: null,
      bill_title: null,
      bill_summary: null,
      person: null,
      issue: { slug: 'government-reform', title: 'Government Reform' },
      fara_registration_number: '7001',
      fara_registration_date: '2026-12-12',
      fara_registrant_name: 'Example Public Affairs',
      fara_foreign_principal_count: 4,
      fara_country_count: 2,
      fara_agent_count: 3,
      fara_foreign_principals: [1, 2, 3, 4].map((id) => ({
        name: `Foreign Principal ${id}`,
        country: id < 3 ? 'Exampleland' : 'Test Republic',
        status: 'Active',
        registration_date: '12/12/2026',
      })),
      accountability_entity_name: 'Example Public Affairs',
      accountability_path: null,
      source_label: 'DOJ FARA records',
      source_url: 'https://efile.fara.gov/ords/f?p=171:130:0',
    };

    render(<MemoryRouter><OfficialFeedCard item={faraEvent} topics={[faraEvent.issue!]} /></MemoryRouter>);
    fireEvent.click(screen.getByRole('button', { name: 'View more' }));
    expect(screen.getByRole('button', { name: 'Choose feed type from Accountability' })).toBeTruthy();
    expect(screen.getByRole('heading', { name: 'DOJ FARA disclosure' })).toBeTruthy();
    expect(screen.getByText('7001')).toBeTruthy();
    expect(screen.getByText('Foreign Principal 1')).toBeTruthy();
    expect(screen.queryByText('Foreign Principal 4')).toBeNull();
    expect(screen.getByText(/does not by itself establish illegal conduct or wrongdoing/i)).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'View all 4 principals' }));
    expect(screen.getByText('Foreign Principal 4')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Show fewer principals' }).getAttribute('aria-expanded')).toBe('true');
    expect(screen.getByRole('link', { name: 'DOJ FARA records' }).getAttribute('href')).toBe(faraEvent.source_url);
  });

  it('shows the bill identity and bill summary on a member vote post', () => {
    const voteEvent: GovernmentFeedEvent = {
      ...event,
      id: 'member-vote:77',
      event_type: 'member_vote',
      label: 'Voted Yea',
      headline: 'Test Representative voted Yea on H.R. 2041',
      source_label: 'Official roll call',
      vote_position: 'Yea',
      vote_question: 'On Passage',
      vote_result: 'Passed',
      vote_chamber: 'house',
      vote_congress: 119,
      vote_session: 2,
      vote_roll_number: 355,
      vote_yea_count: 376,
      vote_nay_count: 43,
      vote_present_count: 0,
      vote_not_voting_count: 12,
      person: {
        person_id: 'test-representative',
        display_name: 'Test Representative',
        party: 'I',
        state: 'MD',
        chamber: 'house',
        photo_url: null,
      },
    };

    render(<MemoryRouter><OfficialFeedCard item={voteEvent} topics={[event.issue!]} /></MemoryRouter>);
    expect(screen.getByText('Voted Yea').className).toContain('bg-emerald-400/15');
    expect(screen.getByRole('button', { name: 'Contact office' })).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Choose feed topic from Housing & Rent' })).toBeTruthy();
    expect(screen.getByRole('heading', { name: 'Official vote result' })).toBeTruthy();
    expect(screen.getByText('On Passage')).toBeTruthy();
    expect(screen.getByText('House roll call 355 · 119th Congress')).toBeTruthy();
    expect(screen.getByLabelText('Official vote count')).toBeTruthy();
    expect(screen.getByText('376')).toBeTruthy();
    expect(screen.getByText('43')).toBeTruthy();
    expect(screen.getByText('12')).toBeTruthy();
    expect(screen.getByText('Bill voted on')).toBeTruthy();
    expect(screen.getByText('H.R. 2041: Housing Supply Act')).toBeTruthy();
    const topicRow = screen.getByRole('button', { name: 'Choose feed topic from Housing & Rent' }).closest('[data-official-card-topic]');
    expect(topicRow?.className).toContain('col-span-2');
    expect(screen.queryByRole('heading', { name: 'What this bill does' })).toBeNull();
    expect(screen.queryByRole('heading', { name: 'What is next for this bill?' })).toBeNull();
    const detailsButton = screen.getByRole('button', { name: 'View more' });
    expect(detailsButton.getAttribute('aria-expanded')).toBe('false');
    fireEvent.click(detailsButton);
    expect(screen.getByRole('button', { name: 'View less' }).getAttribute('aria-expanded')).toBe('true');
    expect(screen.getByRole('heading', { name: 'What this bill does' })).toBeTruthy();
    expect(screen.getByText('Creates grants for cities that approve more affordable housing.')).toBeTruthy();
    expect(screen.getByRole('heading', { name: 'What is next for this bill?' })).toBeTruthy();
    expect(screen.getByText('Passed the House')).toBeTruthy();
    expect(screen.getByText('The Senate must consider and agree to the measure next.')).toBeTruthy();
    expect(screen.getByText(/Passed House by recorded vote/)).toBeTruthy();
    expect(screen.getByRole('link', { name: 'View bill' })).toBeTruthy();
    expect(screen.getByRole('link', { name: 'View member' }).getAttribute('href')).toBe('/politics/people/test-representative');
    expect(screen.getByRole('link', { name: 'Official roll call' })).toBeTruthy();
    expect(screen.getByRole('link', { name: 'Official roll call' }).closest('[data-official-card-links]')?.className).toContain('grid-cols-3');
  });

  it('shows a Nay vote in red', () => {
    const voteEvent: GovernmentFeedEvent = {
      ...event,
      id: 'member-vote:78',
      event_type: 'member_vote',
      label: 'Voted Nay',
      person: {
        person_id: 'test-representative',
        display_name: 'Test Representative',
        party: 'I',
        state: 'MD',
        chamber: 'house',
        photo_url: null,
      },
    };

    render(<MemoryRouter><OfficialFeedCard item={voteEvent} topics={[event.issue!]} /></MemoryRouter>);
    expect(screen.getByText('Voted Nay').className).toContain('bg-rose-400/15');
  });

  it('renders material forecast movement as one source-backed forecast card', () => {
    const forecastEvent: GovernmentFeedEvent = {
      ...event,
      id: 'forecast-move:test',
      forecast_external_id: 81,
      event_type: 'forecast_movement',
      label: 'Material forecast movement',
      headline: 'Yes rose 12 percentage points',
      summary: 'The market-implied probability changed materially.',
      bill_id: null,
      bill_display: null,
      bill_title: null,
      bill_summary: null,
      person: null,
      forecast_provider: 'polymarket',
      forecast_question: 'Will Congress pass the test bill?',
      forecast_options: [
        { label: 'Yes', probability_before: 0.5, probability_after: 0.62, change: 0.12 },
        { label: 'No', probability_before: 0.5, probability_after: 0.38, change: -0.12 },
      ],
      forecast_path: '/forecasts?source=polymarket',
      source_label: 'Polymarket',
      source_url: 'https://polymarket.com/event/test',
    };

    render(<MemoryRouter><OfficialFeedCard item={forecastEvent} topics={[event.issue!]} /></MemoryRouter>);
    expect(screen.getByRole('button', { name: 'Choose feed type from Forecasts' })).toBeTruthy();
    expect(screen.getByRole('heading', { name: 'What moved' })).toBeTruthy();
    expect(screen.getByText('50% → 62%')).toBeTruthy();
    expect(screen.getByRole('link', { name: 'View forecast' }).getAttribute('href')).toBe('/forecasts/external/81');
    expect(screen.queryByRole('heading', { name: 'Official update' })).toBeNull();
  });

  it('restores and changes a private Polymarket prediction on the feed', async () => {
    forecastApi.fetchExternalForecastById.mockResolvedValue({ current_user_choice: 'no' });
    forecastApi.setExternalForecast.mockResolvedValue({ current_user_choice: 'yes' });
    const item: GovernmentFeedEvent = {
      ...event, event_type: 'forecast_opened', forecast_external_id: 93, forecast_status: 'open',
      forecast_options: [{ key: 'yes', label: 'Yes', probability: 0.01 }, { key: 'no', label: 'No', probability: 0.99 }],
      forecast_path: '/forecasts?source=polymarket',
    };
    render(<MemoryRouter><OfficialFeedCard item={item} topics={[]} /></MemoryRouter>);
    expect(screen.getByRole('link', { name: 'View forecast' }).getAttribute('href')).toBe('/forecasts/external/93');
    expect(screen.getByText('Polymarket 1%')).toBeTruthy();
    await waitFor(() => expect(screen.getByRole('button', { name: 'Predict No' }).getAttribute('aria-pressed')).toBe('true'));
    fireEvent.click(screen.getByRole('button', { name: 'Predict Yes' }));
    expect(forecastApi.setExternalForecast).toHaveBeenCalledWith(93, 'yes');
    await screen.findByText(/Prediction saved/);
    expect(screen.getByRole('button', { name: 'Predict Yes' }).getAttribute('aria-pressed')).toBe('true');
  });

  it('saves interactive Yes and No feed-card predictions with clear colors', async () => {
    forecastApi.fetchForecastById.mockResolvedValue({ current_user_choice: null });
    forecastApi.setForecastById.mockResolvedValue({ current_user_choice: 'yes' });
    const forecastEvent: GovernmentFeedEvent = {
      ...event,
      id: 'forecast-opened:test',
      event_type: 'forecast_opened',
      label: 'Forecast opened',
      headline: 'Will the test event happen?',
      summary: 'A civic forecast is open.',
      bill_id: null,
      bill_display: null,
      bill_title: null,
      bill_summary: null,
      person: null,
      forecast_market_id: 42,
      forecast_market_type: 'community',
      forecast_status: 'open',
      forecast_question: 'Will the test event happen?',
      forecast_options: [{ key: 'yes', label: 'Yes' }, { key: 'no', label: 'No' }],
      forecast_path: '/forecasts',
      source_label: 'Civic Forecasts',
      source_url: 'https://example.gov/test',
    };

    render(<MemoryRouter><OfficialFeedCard item={forecastEvent} topics={[event.issue!]} /></MemoryRouter>);
    const yes = screen.getByRole('button', { name: 'Predict Yes' });
    const no = screen.getByRole('button', { name: 'Predict No' });
    expect(yes.className).toContain('border-emerald-400');
    expect(no.className).toContain('border-rose-400');
    fireEvent.click(yes);
    await waitFor(() => expect(forecastApi.setForecastById).toHaveBeenCalledWith(42, 'yes'));
    await waitFor(() => expect(screen.getByText('Your prediction')).toBeTruthy());
    expect(screen.getByRole('button', { name: 'Predict Yes' }).getAttribute('aria-pressed')).toBe('true');
    expect(screen.getByText(/Prediction saved/)).toBeTruthy();
  });

  it('groups representative promises behind one expandable card', () => {
    const promiseEvent: GovernmentFeedEvent = {
      ...event,
      id: 'promise-batch:test',
      event_type: 'promise_created',
      label: 'New representative promises',
      headline: 'Test Representative added 4 documented promises',
      summary: 'Source-backed public commitments.',
      bill_id: null,
      bill_display: null,
      bill_title: null,
      bill_summary: null,
      person: {
        person_id: 'test-representative', display_name: 'Test Representative', party: 'R',
        state: 'TX', chamber: 'house', photo_url: null,
      },
      promise_count: 4,
      promise_path: '/promises/test-representative',
      promise_items: [1, 2, 3, 4].map((id) => ({
        id,
        title: `Promise ${id}`,
        status: id === 1 ? 'in_progress' : 'pending',
        action_record: {
          verdict: id === 1 ? 'kept' : 'pending',
          label: id === 1 ? 'Kept by actions' : 'Pending',
          supporting_actions: id === 1 ? 1 : 0,
          contradicting_actions: 0,
          related_actions: 0,
        },
        path: `/promises/test-representative/${id}`,
      })),
      source_label: 'Official campaign source',
      source_url: 'https://example.gov/promises',
    };

    render(<MemoryRouter><OfficialFeedCard item={promiseEvent} topics={[event.issue!]} /></MemoryRouter>);
    fireEvent.click(screen.getByRole('button', { name: 'View more' }));
    expect(screen.getByRole('button', { name: 'Choose feed type from Promises' })).toBeTruthy();
    expect(screen.getByRole('link', { name: 'Sign in to follow' }).closest('[data-official-card-top-actions]')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Contact office' }).closest('[data-official-card-top-actions]')).toBeTruthy();
    expect(screen.getByText('Republican · Texas · U.S. House Representative')).toBeTruthy();
    expect(screen.getByText('Promise 1')).toBeTruthy();
    expect(screen.getByText('In progress')).toBeTruthy();
    expect(screen.getByText('Kept by actions')).toBeTruthy();
    expect(screen.getByText(/Overall status tracks whether the promised result occurred/)).toBeTruthy();
    expect(screen.queryByText('Promise 4')).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'View all 4 promises' }));
    expect(screen.getByText('Promise 4')).toBeTruthy();
    const promiseLink = screen.getByRole('link', { name: 'View promise record' });
    expect(promiseLink.getAttribute('href')).toBe('/promises/test-representative');
    expect(promiseLink.parentElement?.className).toContain('grid-cols-3');
    expect(Array.from(promiseLink.querySelectorAll('span')).some((span) => span.textContent === 'Promise' && span.className.includes('sm:hidden'))).toBe(true);
  });

  it('limits official cards to one after each three organic cards', () => {
    expect(interleaveOfficialUpdates(['a', 'b', 'c', 'd', 'e', 'f'], ['g1', 'g2'])).toEqual([
      'a', 'b', 'c', 'g1', 'd', 'e', 'f', 'g2',
    ]);
  });
});

it('opens a single external question with its saved prediction and correctly scaled odds', async () => {
  forecastApi.fetchExternalForecastById.mockResolvedValue({
    id: 93, question: 'Will it pass?', current_user_choice: 'no', closes_at: '2099-01-01T00:00:00Z',
    outcomes: [{ key: 'no', label: 'No', probability: 99 }, { key: 'yes', label: 'Yes', probability: 1 }],
  });
  render(<MemoryRouter initialEntries={['/forecasts/external/93']}>
    <Routes><Route path="/forecasts/:kind/:id" element={<ForecastQuestionPage />} /></Routes>
  </MemoryRouter>);
  expect(await screen.findByRole('heading', { name: 'Will it pass?' })).toBeTruthy();
  expect(forecastApi.fetchExternalForecastById).toHaveBeenCalledWith(93);
  expect(screen.getByRole('button', { name: 'Predict No' }).getAttribute('aria-pressed')).toBe('true');
  expect(screen.getByText('Polymarket 99%')).toBeTruthy();
});

it('opens the exact resolved native forecast without taking more predictions', async () => {
  forecastApi.fetchForecastById.mockResolvedValue({
    id: 42, question: 'Did the measure pass?', status: 'resolved', resolved_option: 'yes',
    closes_at: '2020-01-01T00:00:00Z', options: [{ key: 'yes', label: 'Yes' }],
  });
  render(<MemoryRouter initialEntries={['/forecasts/market/42']}>
    <Routes><Route path="/forecasts/:kind/:id" element={<ForecastQuestionPage />} /></Routes>
  </MemoryRouter>);
  expect(await screen.findByRole('heading', { name: 'Did the measure pass?' })).toBeTruthy();
  expect(forecastApi.fetchForecastById).toHaveBeenCalledWith(42);
  expect(screen.queryByRole('button', { name: 'Predict Yes' })).toBeNull();
});
