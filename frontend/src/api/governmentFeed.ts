import { getApiBaseUrl } from './client';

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
    | 'member_vote';
  label: string;
  headline: string;
  summary: string;
  occurred_at: string;
  importance: number;
  bill_id: string | null;
  bill_display: string | null;
  bill_title: string | null;
  bill_summary: string | null;
  bill_current_status?: string | null;
  bill_next_step?: string | null;
  bill_latest_action?: string | null;
  bill_latest_action_date?: string | null;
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

export type GovernmentFeedType = 'all' | 'legislation' | 'votes';

export type GovernmentFeedComment = {
  id: number;
  body: string;
  created_at: string;
  author: { display_name: string };
};

export type GovernmentFeedPage = {
  items: GovernmentFeedEvent[];
  next_offset: number | null;
  has_more: boolean;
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
  options: { limit: number; offset?: number; issueSlug?: string; feedType?: GovernmentFeedType; signal?: AbortSignal },
): Promise<GovernmentFeedPage> {
  const params = new URLSearchParams({
    limit: String(options.limit),
    offset: String(options.offset || 0),
  });
  if (options.issueSlug) params.set('issue_slug', options.issueSlug);
  if (options.feedType && options.feedType !== 'all') params.set('feed_type', options.feedType);
  const response = await fetcher(`${getApiBaseUrl()}/feed/government?${params.toString()}`, { signal: options.signal });
  if (!response.ok) throw new Error('Official congressional updates are temporarily unavailable.');
  const payload = await response.json() as Partial<GovernmentFeedPage>;
  return {
    items: Array.isArray(payload.items) ? payload.items : [],
    next_offset: Number.isInteger(payload.next_offset) ? payload.next_offset as number : null,
    has_more: payload.has_more === true,
  };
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

export async function fetchGovernmentFeedComments(eventId: string, signal?: AbortSignal): Promise<GovernmentFeedComment[]> {
  const response = await fetch(`${getApiBaseUrl()}/feed/government/${encodeURIComponent(eventId)}/comments`, { signal });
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



