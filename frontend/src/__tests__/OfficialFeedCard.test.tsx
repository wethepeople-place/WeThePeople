import { fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';

import { interleaveOfficialUpdates, type GovernmentFeedEvent } from '../api/governmentFeed';
import OfficialFeedCard from '../components/OfficialFeedCard';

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
  it('matches the current feed card and clearly identifies official sourcing', () => {
    const { container } = render(<MemoryRouter><OfficialFeedCard item={event} topics={[event.issue!]} /></MemoryRouter>);
    const card = container.querySelector('[data-official-event-id="bill-action:44"]');
    expect(card?.className).toContain('rounded-xl');
    expect(card?.className).toContain('bg-[#161C28]');
    expect(screen.getByText('Official congressional update � Dec 10, 2026')).toBeTruthy();
    expect(screen.getAllByText('Passed the House').length).toBeGreaterThanOrEqual(2);
    expect(screen.getByRole('link', { name: 'View bill' }).getAttribute('href')).toBe('/politics/bill/hr2041-119');
    expect(screen.getByRole('link', { name: 'Congress.gov' }).getAttribute('href')).toBe(event.source_url);
    expect(screen.getByRole('button', { name: 'Share this official update' })).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Choose feed type from Legislation' })).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Choose feed topic from Housing & Rent' })).toBeTruthy();
    expect(screen.getByRole('link', { name: 'View Housing & Rent agenda' }).getAttribute('href')).toBe('/issues/housing-rent');
    expect(screen.getByRole('link', { name: 'View Housing & Rent jobs' }).getAttribute('href')).toBe('/issues/housing-rent#federal-jobs');
    expect(screen.getByRole('link', { name: 'Forecast Housing & Rent' }).getAttribute('href')).toBe('/forecasts?issue=housing-rent');
    expect(screen.getByRole('button', { name: 'Like official update, 0 likes' })).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Dislike official update, 0 dislikes' })).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Comments, 0' })).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Save official update' })).toBeTruthy();
    expect(screen.getByRole('img', { name: 'Related visual for Housing & Rent' })).toBeTruthy();
    expect(screen.getByRole('heading', { name: 'Official update' })).toBeTruthy();
    expect(screen.getByRole('heading', { name: 'What this bill does' })).toBeTruthy();
    expect(screen.getByRole('heading', { name: 'What is next for this bill?' })).toBeTruthy();
    expect(screen.getByText('The Senate must consider and agree to the measure next.')).toBeTruthy();
    const followLink = screen.getByRole('link', { name: 'Sign in to follow' });
    expect(followLink.getAttribute('href')).toContain('/login?next=');
    expect(followLink.closest('[data-official-card-top-actions]')).toBeTruthy();
    expect(screen.getByRole('list', { name: 'What this bill does' }).querySelectorAll('li')).toHaveLength(3);
    expect(screen.getByText('Prioritizes projects near public transportation and employment centers.')).toBeTruthy();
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
    const photo = screen.getByRole('img', { name: 'Test Representative' });
    expect(photo.getAttribute('src')).toBe(memberEvent.person?.photo_url);
    expect(screen.getByText('Related member')).toBeTruthy();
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
    expect(screen.getByRole('option', { name: 'Money & Influence' })).toBeTruthy();
  });

  it('renders a source-backed donation card with money and influence context', () => {
    const donationEvent: GovernmentFeedEvent = {
      ...event,
      id: `donation:${'a'.repeat(64)}`,
      event_type: 'political_donation',
      label: 'PAC donation',
      headline: 'Example Defense PAC reported $25,000 to Test Representative',
      summary: 'Federal Election Commission records show a $25,000 disbursement. This does not by itself prove influence.',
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
      money_recipient_name: 'Test Representative',
      money_committee_name: 'Example Defense PAC',
      money_cycle: '2026',
      entity_type: 'defense',
      entity_id: 'example-defense',
      person: {
        person_id: 'test-representative',
        display_name: 'Test Representative',
        party: 'I',
        state: 'MD',
        chamber: 'house',
        photo_url: null,
      },
      issue: { slug: 'wars', title: 'Wars' },
      source_label: 'FEC filing',
      source_url: 'https://www.fec.gov/data/disbursements/?committee_id=C00999999',
    };

    render(<MemoryRouter><OfficialFeedCard item={donationEvent} topics={[donationEvent.issue!]} /></MemoryRouter>);
    expect(screen.getByRole('button', { name: 'Choose feed type from Money & Influence' })).toBeTruthy();
    expect(screen.getByRole('heading', { name: 'FEC donation record' })).toBeTruthy();
    expect(screen.getByText('$25,000')).toBeTruthy();
    expect(screen.getByText('Test Representative')).toBeTruthy();
    expect(screen.getByText(/does not by itself prove influence or wrongdoing/i)).toBeTruthy();
    expect(screen.getByRole('heading', { name: 'What the filing shows' })).toBeTruthy();
    expect(screen.getByRole('link', { name: 'FEC filing' }).getAttribute('href')).toBe(donationEvent.source_url);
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
    expect(screen.getByText('House roll call 355 � 119th Congress')).toBeTruthy();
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

  it('limits official cards to one after each three organic cards', () => {
    expect(interleaveOfficialUpdates(['a', 'b', 'c', 'd', 'e', 'f'], ['g1', 'g2'])).toEqual([
      'a', 'b', 'c', 'g1', 'd', 'e', 'f', 'g2',
    ]);
  });
});






