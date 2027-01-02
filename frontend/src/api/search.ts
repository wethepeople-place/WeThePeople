/**
 * Global search API client.
 */

import { getApiBaseUrl } from './client';

const API_BASE = getApiBaseUrl();

// ── Types ──

export interface PoliticianResult {
  person_id: string;
  name: string;
  state: string | null;
  party: string | null;
  chamber: string;
  photo_url: string | null;
}

export interface CompanyResult {
  entity_id: string;
  name: string;
  ticker: string | null;
  sector: string; // 'finance' | 'health' | 'technology' | 'energy'
}

export interface SearchResults {
  politicians: PoliticianResult[];
  companies: CompanyResult[];
  query: string;
}

export type SearchEntityType =
  | 'politician'
  | 'state_legislator'
  | 'company'
  | 'bill'
  | 'story'
  | 'issue'
  | 'promise'
  | 'video'
  | 'discussion'
  | 'solution';

export interface FastSearchResult {
  entity_type: SearchEntityType;
  entity_id: string;
  title: string;
  snippet: string;
  sector: string | null;
  url: string;
}

export interface FastSearchResponse {
  query: string;
  results: FastSearchResult[];
  warning?: string;
}

// ── API Function ──

export async function globalSearch(query: string): Promise<SearchResults> {
  const res = await fetch(`${API_BASE}/search?q=${encodeURIComponent(query)}`);
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export async function fastSearch(
  query: string,
  options: { types?: SearchEntityType[]; limit?: number; signal?: AbortSignal } = {},
): Promise<FastSearchResponse> {
  const params = new URLSearchParams({
    q: query,
    limit: String(options.limit ?? 30),
  });
  if (options.types?.length) params.set('types', options.types.join(','));

  const res = await fetch(`${API_BASE}/search/fast?${params.toString()}`, {
    signal: options.signal,
  });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  const data: FastSearchResponse = await res.json();
  // The search index still uses the original discussion type for community posts.
  return {
    ...data,
    results: data.results.map(result =>
      result.entity_type === 'discussion' && /^[1-9]\d*$/.test(result.entity_id)
        ? { ...result, url: `/?post=${result.entity_id}` }
        : result
    ),
  };
}
