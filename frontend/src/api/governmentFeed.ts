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
  options: { limit: number; offset?: number; issueSlug?: string; signal?: AbortSignal },
): Promise<GovernmentFeedPage> {
  const params = new URLSearchParams({
    limit: String(options.limit),
    offset: String(options.offset || 0),
  });
  if (options.issueSlug) params.set('issue_slug', options.issueSlug);
  const response = await fetcher(`${getApiBaseUrl()}/feed/government?${params.toString()}`, { signal: options.signal });
  if (!response.ok) throw new Error('Official congressional updates are temporarily unavailable.');
  const payload = await response.json() as Partial<GovernmentFeedPage>;
  return {
    items: Array.isArray(payload.items) ? payload.items : [],
    next_offset: Number.isInteger(payload.next_offset) ? payload.next_offset as number : null,
    has_more: payload.has_more === true,
  };
}


