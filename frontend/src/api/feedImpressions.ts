import { getApiBaseUrl } from './client';

type AuthedFetch = (input: RequestInfo, init?: RequestInit) => Promise<Response>;

export const SEEN_FEED_VISIBLE_MS = 700;

export async function fetchSeenFeedKeys(authedFetch: AuthedFetch, signal?: AbortSignal): Promise<string[]> {
  const response = await authedFetch(`${getApiBaseUrl()}/feed/impressions?limit=1500`, { signal });
  if (!response.ok) throw new Error('Seen feed history could not load');
  const payload = await response.json() as { items?: Array<{ item_key?: string }> };
  return (payload.items || []).flatMap((item) => typeof item.item_key === 'string' ? [item.item_key] : []);
}

export async function recordSeenFeedKeys(authedFetch: AuthedFetch, keys: string[]): Promise<void> {
  if (!keys.length) return;
  const response = await authedFetch(`${getApiBaseUrl()}/feed/impressions`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ items: keys.map((item_key) => ({ item_key, visible_ms: SEEN_FEED_VISIBLE_MS })) }),
  });
  if (!response.ok) throw new Error('Seen feed history could not save');
}


