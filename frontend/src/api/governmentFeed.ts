import { getAccessToken } from './browserSession';
import { getApiBaseUrl } from './client';
import { getSiteIdentity } from '../siteIdentity';

export type PromiseActionRecord = {
  verdict: 'kept' | 'broken' | 'mixed' | 'pending' | string;
  label: string;
  supporting_actions: number;
  contradicting_actions: number;
  related_actions: number;
  support_weight?: number;
  contradict_weight?: number;
  alignment_percent?: number | null;
  explanation?: string | null;
  basis?: string | null;
};

export type GovernmentFeedEvent = {
  id: string;
  event_type:
    | 'bill_introduced'
    | 'bill_committee'
    | 'bill_passed_house'
    | 'bill_passed_senate'
    | 'bill_passed_congress'
    | 'bill_sent_to_president'
    | 'bill_enacted'
    | 'bill_vetoed'
    | 'member_sponsored'
    | 'member_vote'
    | 'political_donation'
    | 'roll_call_vote'
    | 'donation_batch'
    | 'forecast_opened'
    | 'forecast_resolved'
    | 'forecast_movement'
    | 'promise_created'
    | 'promise_evidence_added'
    | 'promise_status_changed'
    | 'product_recall'
    | 'sanctions_match'
    | 'sec_filing_batch'
    | 'emissions_report'
    | 'fara_registration_batch'
    | 'congressional_trade_batch'
    | 'lobbying_filing'
    | 'government_contract_award'
    | 'enforcement_action'
    | 'regulatory_comment'
    | 'state_bill_update'
    | 'anomaly_detected'
    | 'closed_influence_loop'
    | 'major_insider_trade'
    | 'health_safety_alert'
    | 'consumer_complaint_spike'
    | 'major_court_event'
    | 'petition_launched'
    | 'petition_milestone'
    | 'petition_updated';
  label: string;
  headline: string;
  summary: string;
  occurred_at: string;
  published_at?: string | null;
  importance: number;
  bill_id: string | null;
  bill_display: string | null;
  bill_title: string | null;
  bill_summary: string | null;
  bill_current_status?: string | null;
  bill_next_step?: string | null;
  bill_latest_action?: string | null;
  bill_latest_action_date?: string | null;
  vote_position?: string | null;
  vote_question?: string | null;
  vote_result?: string | null;
  vote_chamber?: string | null;
  vote_congress?: number | null;
  vote_session?: number | null;
  vote_roll_number?: number | null;
  vote_yea_count?: number | null;
  vote_nay_count?: number | null;
  vote_present_count?: number | null;
  vote_not_voting_count?: number | null;
  vote_members?: Array<{
    person_id: string;
    display_name: string;
    party: string | null;
    state: string | null;
    chamber: string | null;
    photo_url: string | null;
    position: string;
  }>;
  money_amount?: number | null;
  money_entity_name?: string | null;
  money_recipient_name?: string | null;
  money_committee_name?: string | null;
  money_cycle?: string | null;
  money_recipient_count?: number | null;
  money_recipients?: Array<{
    person_id: string;
    display_name: string;
    party: string | null;
    state: string | null;
    chamber: string | null;
    photo_url: string | null;
    amount: number;
    candidate_id?: string | null;
  }>;
  forecast_market_id?: number | null;
  forecast_external_id?: number | null;
  forecast_market_type?: string | null;
  forecast_provider?: string | null;
  forecast_status?: string | null;
  forecast_question?: string | null;
  forecast_options?: Array<{
    key?: string;
    label?: string;
    probability?: number;
    probability_before?: number;
    probability_after?: number;
    change?: number;
  }>;
  forecast_closes_at?: string | null;
  forecast_resolves_at?: string | null;
  forecast_resolved_option?: string | null;
  forecast_resolution_criteria?: string | null;
  forecast_resolution_reason?: string | null;
  forecast_path?: string | null;
  promise_id?: number | null;
  promise_person_id?: string | null;
  promise_title?: string | null;
  promise_count?: number | null;
  promise_items?: Array<{
    id: number;
    title: string;
    description?: string | null;
    status?: string | null;
    action_record?: PromiseActionRecord | null;
    category?: string | null;
    source_url?: string | null;
    promise_date?: string | null;
    path: string;
  }>;
  promise_status?: string | null;
  promise_action_record?: PromiseActionRecord | null;
  promise_previous_status?: string | null;
  promise_progress?: number | null;
  promise_evidence_title?: string | null;
  promise_evidence_status?: string | null;
  promise_path?: string | null;
  petition_id?: number | null;
  petition_path?: string | null;
  petition_status?: string | null;
  petition_signature_count?: number | null;
  petition_signature_goal?: number | null;
  petition_target_name?: string | null;
  petition_scope?: string | null;
  recall_agency?: string | null;
  recall_number?: string | null;
  recall_classification?: string | null;
  recall_status?: string | null;
  recall_component?: string | null;
  recall_product?: string | null;
  recall_reason?: string | null;
  recall_consequence?: string | null;
  recall_remedy?: string | null;
  sanction_authority?: string | null;
  sanction_status?: string | null;
  sanction_programs?: string | null;
  sanction_record_name?: string | null;
  sanction_checked_at?: string | null;
  sec_filing_date?: string | null;
  sec_filing_count?: number | null;
  sec_form_types?: string[];
  sec_filings?: Array<{
    accession_number: string;
    form_type: string;
    description?: string | null;
    filing_url: string;
  }>;
  emission_reporting_year?: number | null;
  emission_total_co2e?: number | null;
  emission_previous_year?: number | null;
  emission_previous_total_co2e?: number | null;
  emission_yoy_change?: number | null;
  emission_yoy_change_pct?: number | null;
  emission_direction?: string | null;
  emission_facility_count?: number | null;
  emission_facilities?: Array<{
    facility_id?: string | null;
    facility_name: string;
    state?: string | null;
    total_co2e: number;
    source_url: string;
  }>;
  fara_registration_number?: string | null;
  fara_registration_date?: string | null;
  fara_registrant_name?: string | null;
  fara_foreign_principal_count?: number | null;
  fara_foreign_principals?: Array<{
    name: string;
    country?: string | null;
    status?: string | null;
    registration_date?: string | null;
  }>;
  fara_country_count?: number | null;
  fara_agent_count?: number | null;
  influence_entity_name?: string | null;
  influence_path?: string | null;
  influence_amount?: number | null;
  influence_period?: string | null;
  influence_record_count?: number | null;
  influence_records?: Array<{
    asset?: string | null;
    ticker?: string | null;
    transaction_type?: string | null;
    amount_range?: string | null;
    transaction_date?: string | null;
    owner?: string | null;
    reporting_gap?: string | null;
    registrant?: string | null;
    client?: string | null;
    issues?: string | null;
    government_entities?: string | null;
    specific_issues?: string | null;
    amount?: number | null;
    award_id?: string | null;
    description?: string | null;
    agency?: string | null;
    start_date?: string | null;
    end_date?: string | null;
    contract_type?: string | null;
    title?: string | null;
    penalty_amount?: number | null;
    enforcement_type?: string | null;
    case_date?: string | null;
    bill_id?: string | null;
    identifier?: string | null;
    sponsor?: string | null;
    docket_id?: string | null;
    document_id?: string | null;
    source_url?: string | null;
  }>;
  influence_type?: string | null;
  influence_agency?: string | null;
  influence_disclaimer?: string | null;
  accountability_entity_name?: string | null;
  accountability_path?: string | null;
  entity_type?: string | null;
  entity_id?: string | null;
  person: {
    person_id: string;
    display_name: string;
    party: string | null;
    state: string | null;
    chamber: string | null;
    photo_url: string | null;
  } | null;
  issue: { slug: string; title: string } | null;
  source_label: string;
  source_url: string;
  like_count?: number;
  dislike_count?: number;
  comment_count?: number;
  liked?: boolean;
  disliked?: boolean;
  saved?: boolean;
};

export type GovernmentFeedType =
  | 'all' | 'legislation' | 'votes' | 'money' | 'forecasts' | 'promises' | 'petitions' | 'accountability'
  | 'money.donations' | 'money.trades' | 'money.lobbying' | 'money.contracts' | 'money.enforcement'
  | 'accountability.recalls' | 'accountability.sanctions' | 'accountability.sec_filings'
  | 'accountability.emissions' | 'accountability.fara' | 'accountability.regulatory_comments'
  | 'accountability.state_bills' | 'accountability.anomalies' | 'accountability.influence_loops'
  | 'accountability.insider_trades' | 'accountability.fda_safety'
  | 'accountability.cfpb_complaints' | 'accountability.courts';

export const GOVERNMENT_FEED_TYPES: GovernmentFeedType[] = [
  'all', 'legislation', 'votes', 'money', 'forecasts', 'promises', 'petitions', 'accountability',
  'money.donations', 'money.trades', 'money.lobbying', 'money.contracts', 'money.enforcement',
  'accountability.recalls', 'accountability.sanctions', 'accountability.sec_filings',
  'accountability.emissions', 'accountability.fara', 'accountability.regulatory_comments',
  'accountability.state_bills', 'accountability.anomalies', 'accountability.influence_loops',
  'accountability.insider_trades', 'accountability.fda_safety',
  'accountability.cfpb_complaints', 'accountability.courts',
];

export const FEED_PREFERENCE_KEYS = [
  'community', 'system', 'legislation', 'votes', 'money', 'forecasts', 'promises', 'accountability', 'petitions',
  'money.donations', 'money.trades', 'money.lobbying', 'money.contracts', 'money.enforcement',
  'accountability.recalls', 'accountability.sanctions', 'accountability.sec_filings',
  'accountability.emissions', 'accountability.fara', 'accountability.regulatory_comments',
  'accountability.state_bills', 'accountability.anomalies', 'accountability.influence_loops',
  'accountability.insider_trades', 'accountability.fda_safety',
  'accountability.cfpb_complaints', 'accountability.courts',
] as const;

export type FeedPreferenceKey = typeof FEED_PREFERENCE_KEYS[number];
export type FeedPreferences = {
  hidden_types: FeedPreferenceKey[];
  community_scope: 'everyone' | 'following';
};

export const DEFAULT_FEED_PREFERENCES: FeedPreferences = {
  hidden_types: [],
  community_scope: 'everyone',
};

export type GovernmentFeedComment = {
  id: number;
  body: string;
  created_at: string;
  author: { display_name: string };
  reactions: Record<'like' | 'disagree', number>;
  viewer_reactions: Array<'like' | 'disagree'>;
  viewer_bookmarked: boolean;
};

export type GovernmentFeedPage = {
  items: GovernmentFeedEvent[];
  next_offset: number | null;
  has_more: boolean;
  ranking_token: string | null;
};

export type SystemEventPublishState = 'pending' | 'published' | 'suppressed';
export type SystemEventBackfillStatus = 'live' | 'backfilled' | 'pending' | 'failed';

export type AdminSystemEvent = {
  id: string;
  event_type: string;
  label: string;
  headline: string;
  summary: string;
  occurred_at: string;
  issue: { slug: string; title: string } | null;
  bill_id: string | null;
  person: GovernmentFeedEvent['person'];
  source_type: string;
  source_record_id: string;
  source_label: string;
  source_url: string;
  publish_state: SystemEventPublishState;
  suppression_reason: string | null;
  backfill_status: SystemEventBackfillStatus;
  published_at: string | null;
  first_seen_at: string;
  last_seen_at: string;
  updated_at: string;
};

export type AdminSystemEventSource = {
  source_type: string;
  source_label: string;
  total: number;
  published: number;
  suppressed: number;
  pending: number;
  failed: number;
  last_seen_at: string | null;
  last_event_seen_at: string | null;
  last_reconciled_at: string | null;
  hours_since_seen: number | null;
  health: 'healthy' | 'delayed' | 'stale' | 'attention' | 'paused' | 'event_driven';
  monitoring_mode: 'scheduled' | 'event_driven';
  is_paused: boolean;
  daily_publish_cap: number | null;
  control_updated_at: string | null;
  suppression_reasons: Record<string, number>;
};

export type AdminSystemEventPage = {
  items: AdminSystemEvent[];
  total: number;
  next_offset: number | null;
  has_more: boolean;
  backfill: Record<SystemEventBackfillStatus | 'total', number>;
  sources: AdminSystemEventSource[];
};

export function interleaveOfficialUpdates<T, G>(organic: T[], official: G[], spacing = 3): Array<T | G> {
  if (!organic.length) return [...official];
  const result: Array<T | G> = [];
  let officialIndex = 0;
  organic.forEach((entry, index) => {
    result.push(entry);
    if ((index + 1) % spacing === 0 && officialIndex < official.length) {
      result.push(official[officialIndex++]);
    }
  });
  while (officialIndex < official.length) result.push(official[officialIndex++]);
  return result;
}

type FeedFetcher = (input: RequestInfo, init?: RequestInit) => Promise<Response>;

export async function fetchGovernmentFeed(
  fetcher: FeedFetcher,
  options: { limit: number; offset?: number; issueSlug?: string; feedType?: GovernmentFeedType; hiddenTypes?: FeedPreferenceKey[]; rankingToken?: string | null; signal?: AbortSignal },
): Promise<GovernmentFeedPage> {
  const params = new URLSearchParams({
    limit: String(options.limit),
    offset: String(options.offset || 0),
  });
  if (options.issueSlug) params.set('issue_slug', options.issueSlug);
  if (options.feedType && options.feedType !== 'all') params.set('feed_type', options.feedType);
  if (options.hiddenTypes?.length) params.set('hidden_types', options.hiddenTypes.join(','));
  if (options.rankingToken) params.set('ranking_token', options.rankingToken);
  const response = await fetcher(`${getApiBaseUrl()}/feed/government?${params.toString()}`, { signal: options.signal });
  if (!response.ok) throw new Error('Official congressional updates are temporarily unavailable.');
  const payload = await response.json() as Partial<GovernmentFeedPage>;
  return {
    items: Array.isArray(payload.items) ? payload.items : [],
    next_offset: Number.isInteger(payload.next_offset) ? payload.next_offset as number : null,
    has_more: payload.has_more === true,
    ranking_token: typeof payload.ranking_token === 'string' ? payload.ranking_token : null,
  };
}

export async function fetchGovernmentFeedEvent(
  fetcher: FeedFetcher,
  eventId: string,
  signal?: AbortSignal,
): Promise<GovernmentFeedEvent> {
  const response = await fetcher(`${getApiBaseUrl()}/feed/government/${encodeURIComponent(eventId)}`, { signal });
  if (!response.ok) throw new Error(response.status === 404 ? 'This official update is unavailable.' : 'The official update could not be loaded.');
  return await response.json() as GovernmentFeedEvent;
}

export function governmentFeedShareUrl(eventId: string): string {
  const encodedId = encodeURIComponent(eventId);
  if (import.meta.env.VITE_SITE_IDENTITY === 'politicsgram') {
    return new URL(`/share/government/${encodedId}`, getSiteIdentity().origin).toString();
  }
  const path = `${getApiBaseUrl()}/feed/government/${encodedId}/preview`;
  if (/^https?:\/\//i.test(path)) return path;
  return new URL(path, window.location.origin).toString();
}

export async function fetchFeedPreferences(fetcher: FeedFetcher): Promise<FeedPreferences> {
  const response = await fetcher(`${getApiBaseUrl()}/feed/government/preferences`);
  if (!response.ok) throw new Error('Your feed preferences could not be loaded.');
  const payload = await response.json() as Partial<FeedPreferences>;
  const hidden = Array.isArray(payload.hidden_types)
    ? payload.hidden_types.filter((value): value is FeedPreferenceKey => FEED_PREFERENCE_KEYS.includes(value as FeedPreferenceKey))
    : [];
  return {
    hidden_types: Array.from(new Set(hidden)),
    community_scope: payload.community_scope === 'following' ? 'following' : 'everyone',
  };
}

export async function updateFeedPreferences(fetcher: FeedFetcher, preferences: FeedPreferences): Promise<FeedPreferences> {
  const response = await fetcher(`${getApiBaseUrl()}/feed/government/preferences`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(preferences),
  });
  if (!response.ok) throw new Error('Your feed preferences could not be saved.');
  return await response.json() as FeedPreferences;
}

export async function fetchAdminSystemEvents(
  fetcher: FeedFetcher,
  options: {
    limit?: number;
    offset?: number;
    feedType?: GovernmentFeedType;
    eventType?: string;
    sourceType?: string;
    publishState?: SystemEventPublishState | '';
    backfillStatus?: SystemEventBackfillStatus | '';
    query?: string;
    signal?: AbortSignal;
  } = {},
): Promise<AdminSystemEventPage> {
  const params = new URLSearchParams({
    limit: String(options.limit || 50),
    offset: String(options.offset || 0),
  });
  if (options.feedType && options.feedType !== 'all') params.set('feed_type', options.feedType);
  if (options.eventType) params.set('event_type', options.eventType);
  if (options.sourceType) params.set('source_type', options.sourceType);
  if (options.publishState) params.set('publish_state', options.publishState);
  if (options.backfillStatus) params.set('backfill_status', options.backfillStatus);
  if (options.query?.trim()) params.set('q', options.query.trim());
  const response = await fetcher(`${getApiBaseUrl()}/feed/government/admin/posts?${params.toString()}`, {
    signal: options.signal,
  });
  if (!response.ok) {
    throw new Error(response.status === 403 ? 'Administrator access is required.' : 'System events could not load.');
  }
  const payload = await response.json() as Partial<AdminSystemEventPage>;
  return {
    items: Array.isArray(payload.items) ? payload.items : [],
    total: Number.isInteger(payload.total) ? payload.total as number : 0,
    next_offset: Number.isInteger(payload.next_offset) ? payload.next_offset as number : null,
    has_more: payload.has_more === true,
    backfill: {
      total: Number(payload.backfill?.total || 0),
      live: Number(payload.backfill?.live || 0),
      backfilled: Number(payload.backfill?.backfilled || 0),
      pending: Number(payload.backfill?.pending || 0),
      failed: Number(payload.backfill?.failed || 0),
    },
    sources: Array.isArray(payload.sources) ? payload.sources : [],
  };
}

export async function updateAdminSystemEventSource(
  fetcher: FeedFetcher,
  sourceType: string,
  settings: { is_paused: boolean; daily_publish_cap: number | null },
): Promise<AdminSystemEventSource> {
  const response = await fetcher(
    `${getApiBaseUrl()}/feed/government/admin/sources/${encodeURIComponent(sourceType)}`,
    {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(settings),
    },
  );
  if (!response.ok) {
    throw new Error(response.status === 403 ? 'Administrator access is required.' : 'Source controls could not be saved.');
  }
  return response.json() as Promise<AdminSystemEventSource>;
}

export async function setGovernmentFeedReaction(
  fetcher: FeedFetcher,
  eventId: string,
  reaction: 'like' | 'disagree',
  active: boolean,
): Promise<Pick<GovernmentFeedEvent, 'like_count' | 'dislike_count' | 'comment_count' | 'liked' | 'disliked' | 'saved'>> {
  const response = await fetcher(`${getApiBaseUrl()}/feed/government/${encodeURIComponent(eventId)}/reaction/${reaction}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ active }),
  });
  if (!response.ok) throw new Error('Your reaction could not be saved.');
  return response.json();
}

export async function setGovernmentFeedBookmark(fetcher: FeedFetcher, eventId: string, active: boolean) {
  const response = await fetcher(`${getApiBaseUrl()}/feed/government/${encodeURIComponent(eventId)}/bookmark`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ active }),
  });
  if (!response.ok) throw new Error('This official update could not be saved.');
  return response.json() as Promise<Pick<GovernmentFeedEvent, 'like_count' | 'dislike_count' | 'comment_count' | 'liked' | 'disliked' | 'saved'>>;
}

export async function fetchGovernmentFeedComments(eventId: string, signal?: AbortSignal, preview = false): Promise<GovernmentFeedComment[]> {
  const token = getAccessToken();
  const response = await fetch(`${getApiBaseUrl()}/feed/government/${encodeURIComponent(eventId)}/comments${preview ? '?limit=3' : ''}`, {
    credentials: 'include',
    signal,
    headers: token ? { Authorization: `Bearer ${token}` } : undefined,
  });
  if (!response.ok) throw new Error('Comments could not load.');
  const payload = await response.json();
  return Array.isArray(payload) ? payload : [];
}

export async function createGovernmentFeedComment(fetcher: FeedFetcher, eventId: string, body: string): Promise<GovernmentFeedComment> {
  const response = await fetcher(`${getApiBaseUrl()}/feed/government/${encodeURIComponent(eventId)}/comments`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ body }),
  });
  if (!response.ok) throw new Error('Comment could not be posted.');
  return response.json();
}

export async function setGovernmentFeedCommentReaction(fetcher: FeedFetcher, commentId: number, reaction: 'like' | 'disagree', active: boolean): Promise<GovernmentFeedComment> {
  const response = await fetcher(`${getApiBaseUrl()}/feed/government/comments/${commentId}/reaction/${reaction}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ active }),
  });
  if (!response.ok) throw new Error('Comment reaction could not be saved.');
  return response.json();
}

export async function setGovernmentFeedCommentBookmark(fetcher: FeedFetcher, commentId: number, active: boolean): Promise<GovernmentFeedComment> {
  const response = await fetcher(`${getApiBaseUrl()}/feed/government/comments/${commentId}/bookmark`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ active }),
  });
  if (!response.ok) throw new Error('Saved comment could not be updated.');
  return response.json();
}


