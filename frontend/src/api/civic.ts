import { getAccessToken, getSessionCacheScope } from './browserSession';
import { apiClient, getApiBaseUrl } from './client';
import type { PersonActivityEntry, PersonVoteEntry } from './types';

const BASE = getApiBaseUrl();

class RequestTimeoutError extends Error {}

async function apiFetch<T>(path: string, options?: { method?: string; body?: unknown; params?: Record<string, string | number>; cache?: RequestCache; timeoutMs?: number; signal?: AbortSignal }): Promise<T> {
  // BASE can be a relative path like "/api" (prod, same-origin) or an absolute
  // URL like "https://api.wethepeople.place" (local dev with VITE_API_BASE_URL).
  // `new URL("/api/...")` without a base throws "Invalid URL" - that's the
  // "failed to construct URL" error users were hitting on /civic/verify.
  // Fix: pass window.location.origin as the base so relative paths resolve.
  const raw = `${BASE}${path}`;
  const origin = typeof window !== 'undefined' ? window.location.origin : 'http://localhost';
  const url = new URL(raw, origin);
  if (options?.params) {
    Object.entries(options.params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== '') url.searchParams.set(k, String(v));
    });
  }
  const method = options?.method || 'GET';
  const controller = new AbortController();
  const abortFromCaller = () => controller.abort();
  options?.signal?.addEventListener('abort', abortFromCaller, { once: true });
  const timeoutId = globalThis.setTimeout(() => controller.abort(), options?.timeoutMs ?? 30_000);
  try {
    const token = getAccessToken();
    const res = await fetch(url.toString(), {
      credentials: 'include',
      method,
      cache: options?.cache,
      signal: controller.signal,
      headers: {
        'Content-Type': 'application/json',
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
      ...(options?.body ? { body: JSON.stringify(options.body) } : {}),
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: res.statusText }));
      if (res.status === 409 && err.detail?.duplicate) {
        throw Object.assign(new Error(err.detail.message), { duplicateLink: err.detail });
      }
      throw new Error(err.detail || res.statusText);
    }
    if (res.status === 204) return undefined as T;
    return res.json();
  } catch (reason) {
    if ((reason as { name?: string })?.name === 'AbortError') {
      if (options?.signal?.aborted) throw new Error('The request was cancelled.');
      throw new RequestTimeoutError('The request timed out. Please try again.');
    }
    throw reason;
  } finally {
    globalThis.clearTimeout(timeoutId);
    options?.signal?.removeEventListener('abort', abortFromCaller);
  }
}

// Promises

export interface PromiseItem {
  id: number;
  person_id: string;
  person_name: string;
  title: string;
  description: string;
  source_url: string;
  promise_date: string | null;
  category: string;
  status: string;
  retire_reason: string | null;
  progress: number;
  confidence_score: number | null;
  hot_score: number | null;
  linked_bill_ids: string[];
  linked_action_ids: number[];
  evidence_reviews?: PromiseEvidenceReviewItem[];
  evidence_process?: PromiseEvidenceProcess;
  action_verdict?: PromiseActionVerdict;
  milestones: MilestoneItem[];
  created_at: string;
}

export interface PromiseActionVerdict {
  verdict: 'kept' | 'broken' | 'mixed' | 'pending';
  label: string;
  supporting_actions: number;
  contradicting_actions: number;
  related_actions: number;
  support_weight: number;
  contradict_weight: number;
  alignment_percent: number | null;
  explanation: string;
  basis: 'approved_votes_and_bill_sponsorship';
}

export interface PromiseActionCounts {
  total: number;
  kept: number;
  broken: number;
  mixed: number;
  pending: number;
}

export interface PromiseEvidenceReviewItem {
  id: number;
  evidence_type: 'bill' | 'vote';
  evidence_key: string;
  bill_id: string | null;
  vote_id: number | null;
  disposition: 'supports' | 'contradicts' | 'related';
  rationale: string;
  confidence: number | null;
  reviewer: string | null;
  source_revision: string | null;
  reviewed_at: string | null;
}

export interface PromiseEvidenceProcess {
  discovered: number;
  reviewed: number;
  approved: number;
  rejected: number;
  pending: number;
  last_reviewed_at: string | null;
  revisions: string[];
  rule: string;
}

export interface MilestoneItem {
  id: number;
  title: string;
  description: string;
  evidence_url: string;
  status: string;
  achieved_date: string | null;
}

export interface PromiseCounts {
  total: number;
  pending: number;
  in_progress: number;
  partially_fulfilled: number;
  fulfilled: number;
  broken: number;
  retired: number;
}

export interface PromiseCandidate {
  person_id: string;
  bioguide_id: string;
  display_name: string;
  chamber: string;
  state: string | null;
  party: string | null;
  photo_url: string | null;
  promise_counts: PromiseCounts;
  action_counts?: PromiseActionCounts;
}

export function fetchPromises(params: Record<string, string | number> = {}) {
  return apiFetch<{ total: number; items: PromiseItem[] }>('/civic/promises', { params });
}

export function fetchPromise(id: number) {
  return apiFetch<PromiseItem>(`/civic/promises/${id}`);
}

export function fetchPromiseCandidates(params: Record<string, string | number> = {}) {
  return apiFetch<{ total: number; limit: number; offset: number; items: PromiseCandidate[] }>(
    '/civic/promises/candidates',
    { params },
  );
}

export function fetchCandidatePromises(personId: string) {
  return apiFetch<{ candidate: PromiseCandidate; items: PromiseItem[] }>(
    `/civic/promises/candidates/${encodeURIComponent(personId)}`,
  );
}


export type CommunityEvidenceChoice = 'supports' | 'contradicts' | 'related' | 'irrelevant';

export interface CommunityEvidenceSummary {
  total: number;
  counts: Record<CommunityEvidenceChoice, number>;
  leading_choice: CommunityEvidenceChoice | null;
  consensus_percent: number | null;
  my_choice: CommunityEvidenceChoice | null;
  official_effect: false;
}

export interface CommunityEvidenceItem {
  review_id: number;
  promise: { id: number; title: string; description: string; category: string };
  evidence_type: 'bill' | 'vote';
  evidence_key: string;
  bill_id: string | null;
  vote_id: number | null;
  discovery_score: number | null;
  evidence: {
    title: string;
    summary: string;
    member_action: string | null;
    source_url: string | null;
    destination: string | null;
  };
  community: CommunityEvidenceSummary;
}

export interface PromiseCommunityReviewResponse {
  candidate: { person_id: string; display_name: string };
  total: number;
  limit: number;
  offset: number;
  items: CommunityEvidenceItem[];
  rule: string;
}

export function fetchPromiseCommunityReview(personId: string) {
  return apiFetch<PromiseCommunityReviewResponse>(
    `/civic/promises/candidates/${encodeURIComponent(personId)}/community-review`,
  );
}

export function voteOnPromiseEvidence(reviewId: number, choice: CommunityEvidenceChoice) {
  return apiFetch<{ review_id: number; community: CommunityEvidenceSummary; message: string }>(
    `/civic/promises/evidence/${reviewId}/community-vote`,
    { method: 'POST', body: { choice } },
  );
}

export interface PromisePublicRecordData {
  activity: PersonActivityEntry[];
  votes: PersonVoteEntry[];
}

export async function fetchPromisePublicRecord(personId: string): Promise<PromisePublicRecordData> {
  const [firstActivity, firstVotes] = await Promise.all([
    apiClient.getPersonActivity(personId, { limit: 500, offset: 0 }),
    apiClient.getPersonVotes(personId, { limit: 200, offset: 0 }),
  ]);

  const activity = [...firstActivity.entries];
  for (let offset = activity.length; offset < firstActivity.total; offset = activity.length) {
    const page = await apiClient.getPersonActivity(personId, { limit: 500, offset });
    if (!page.entries.length) break;
    activity.push(...page.entries);
  }

  const votes = [...firstVotes.votes];
  for (let offset = votes.length; offset < firstVotes.total; offset = votes.length) {
    const page = await apiClient.getPersonVotes(personId, { limit: 200, offset });
    if (!page.votes.length) break;
    votes.push(...page.votes);
  }

  return { activity, votes };
}

export function createPromise(data: {
  person_id: string; person_name?: string; title: string; description?: string;
  source_url?: string; promise_date?: string; category?: string;
}) {
  return apiFetch<PromiseItem>('/civic/promises', { method: 'POST', body: data });
}

// Proposals

export interface ProposalItem {
  id: number;
  title: string;
  body: string;
  category: string;
  sector: string;
  status: string;
  upvotes: number;
  downvotes: number;
  confidence_score: number | null;
  hot_score: number | null;
  published_at: string | null;
  created_at: string;
}

export function fetchProposals(params: Record<string, string | number> = {}) {
  return apiFetch<{ total: number; items: ProposalItem[] }>('/civic/proposals', { params });
}

export function createProposal(data: { title: string; body: string; category?: string; sector?: string }) {
  return apiFetch<{ id: number }>('/civic/proposals', { method: 'POST', body: data });
}

// Voting

export function castVote(targetType: string, targetId: number, value: 1 | -1) {
  return apiFetch<{ action: string; value?: number }>('/civic/vote', { method: 'POST', body: { target_type: targetType, target_id: targetId, value } });
}

// ?? Civic forecasts (non-monetary) ??

export interface ForecastMarket {
  id: number;
  market_type: 'bill' | 'election' | 'community';
  subject_id: string;
  question: string;
  bill_title: string | null;
  bill_summary: string | null;
  options: Array<{ key: string; label: string; party?: string | null; responses: number | null; share: number | null }>;
  status: 'pending' | 'open' | 'locked' | 'resolved' | 'void' | 'rejected';
  closes_at: string;
  source_url: string;
  response_count: number | null;
  privacy_threshold: number;
  current_user_choice: string | null;
  context_title?: string | null;
  context_bullets?: string[];
  context_source?: string | null;
  resolved_option: string | null;
  resolution_source_url: string | null;
  resolution_reason: string | null;
  resolved_at: string | null;
  rules: string;
  topic_slug?: string | null;
  resolves_at?: string | null;
  resolution_criteria?: string | null;
  background_url?: string | null;
  community_submitted?: boolean;
  creator?: { id: number; display_name: string } | null;
  review_reason?: string | null;
  created_at?: string;
}

export function fetchOpenForecasts(marketType?: 'bill' | 'election' | 'community', issueSlug?: string) {
  return apiFetch<{ items: ForecastMarket[]; privacy_threshold: number }>('/forecasts', {
    params: {
      ...(marketType ? { market_type: marketType } : {}),
      ...(issueSlug ? { issue_slug: issueSlug } : {}),
    },
  });
}

export function fetchForecastById(marketId: number) {
  return apiFetch<ForecastMarket>(`/forecasts/market/${marketId}`);
}

export function setForecastById(marketId: number, optionKey: string) {
  return apiFetch<ForecastMarket>(`/forecasts/market/${marketId}`, { method: 'PUT', body: { option_key: optionKey } });
}

export interface ExternalForecastMarket {
  id: number; provider_market_id: string; question: string;
  outcomes: Array<{ key: string; label: string; probability: number; responses: number | null; share: number | null }>;
  volume: number; liquidity: number; closes_at: string; source_url: string;
  observed_at: string; quality_score: number; matched_market_id: number | null; label: string;
  response_count: number | null; privacy_threshold: number; current_user_choice: string | null; rules: string;
  context_title?: string | null; context_bullets?: string[]; context_source?: string | null;
}

export function fetchExternalForecasts(limit = 50, offset = 0, issueSlug?: string) {
  return apiFetch<{ provider: 'polymarket'; total: number; limit: number; offset: number; items: ExternalForecastMarket[] }>('/forecasts/external', {
    params: { limit, offset, ...(issueSlug ? { issue_slug: issueSlug } : {}) },
  });
}

export function fetchExternalForecastById(id: number) {
  return apiFetch<ExternalForecastMarket>(`/forecasts/external/${id}`);
}

export function setExternalForecast(externalMarketId: number, optionKey: string) {
  return apiFetch<ExternalForecastMarket>(`/forecasts/external/${externalMarketId}`, { method: 'PUT', body: { option_key: optionKey } });
}

export function fetchBillForecast(billId: string) {
  return apiFetch<ForecastMarket>(`/forecasts/bills/${encodeURIComponent(billId)}`);
}

export function setBillForecast(billId: string, optionKey: string) {
  return apiFetch<ForecastMarket>(`/forecasts/bills/${encodeURIComponent(billId)}`, { method: 'PUT', body: { option_key: optionKey } });
}

export function setElectionForecast(contestToken: string, optionKey: string) {
  return apiFetch<ForecastMarket>('/forecasts/elections', { method: 'PUT', body: { contest_token: contestToken, option_key: optionKey } });
}

export function fetchElectionForecast(contestToken: string) {
  return apiFetch<ForecastMarket>('/forecasts/elections/market', { method: 'POST', body: { contest_token: contestToken } });
}

export interface CommunityForecastDraft {
  question: string;
  topic_slug: string;
  closes_at: string;
  resolves_at: string;
  resolution_criteria: string;
  source_url: string;
  background_url?: string;
}

export interface SimilarForecast {
  id: number;
  question: string;
  status: string;
  score: number;
}

export function findSimilarForecasts(question: string) {
  return apiFetch<{ items: SimilarForecast[] }>('/forecasts/community/similar', { params: { question } });
}

export function submitCommunityForecast(data: CommunityForecastDraft) {
  return apiFetch<{ id: number; status: 'pending'; question: string; message: string }>('/forecasts/community', { method: 'POST', body: data });
}

export function setCommunityForecast(marketId: number, optionKey: string) {
  return apiFetch<ForecastMarket>(`/forecasts/community/${marketId}/prediction`, { method: 'PUT', body: { option_key: optionKey } });
}

export function fetchCommunityForecastReviewQueue() {
  return apiFetch<{ items: ForecastMarket[] }>('/forecasts/admin/community-submissions');
}

export function reviewCommunityForecast(marketId: number, decision: 'approved' | 'rejected', reason: string) {
  return apiFetch<{ id: number; status: string; question: string }>(`/forecasts/admin/community-submissions/${marketId}/review`, {
    method: 'POST', body: { decision, reason },
  });
}

export interface CitizenSolution {
  id: number;
  creator_user_id: number;
  creator_display_name: string;
  issue_slug: string;
  title: string;
  summary: string;
  body?: string;
  status: string;
  latest_revision_number: number;
  vote_totals: { support: number; oppose: number; total_ballots: number };
  current_user_choice: 'support' | 'oppose' | null;
  vote_rule: string;
  vote_choices: Array<'support' | 'oppose'>;
  created_at: string;
  updated_at: string;
  discussion_post_id: number | null;
  video_link?: DiscussionVideoLink | null;
  duplicate_of_solution_id?: number | null;
  message?: string;
}

export function fetchSolutions(issueSlug: string, offset = 0, limit = 20) {
  return apiFetch<{ total: number; limit: number; offset: number; items: CitizenSolution[] }>('/solutions', { params: { issue_slug: issueSlug, offset, limit } });
}

export function createCitizenSolution(data: { issue_slug: string; title: string; summary: string; body: string; video_url?: string | null }) {
  return apiFetch<CitizenSolution>('/solutions', { method: 'POST', body: data });
}

export function setSolutionVote(solutionId: number, choice: 'support' | 'oppose' | null) {
  return apiFetch<{ current_user_choice: 'support' | 'oppose' | null; vote_totals: CitizenSolution['vote_totals']; vote_rule: string }>(`/solutions/${solutionId}/vote`, { method: 'PUT', body: { choice } });
}

export function fetchSolution(issueSlug: string, solutionId: number) {
  return apiFetch<CitizenSolution>(`/solutions/${solutionId}`, { params: { issue_slug: issueSlug } });
}

export interface SolutionRevisionItem {
  revision_number: number; title: string; summary: string; body: string;
  change_note: string; created_at: string; editor_display_name: string;
}

export function fetchSolutionRevisions(solutionId: number) {
  return apiFetch<{ solution_id: number; latest_revision_number: number; items: SolutionRevisionItem[] }>(`/solutions/${solutionId}/revisions`);
}

export function reviseSolution(solutionId: number, data: { title: string; summary: string; body: string; change_note: string }) {
  return apiFetch<CitizenSolution>(`/solutions/${solutionId}`, { method: 'PUT', body: data });
}

export interface PublicDiscussionDetail {
  id: number; body: string; author: { id: number | null; display_name: string; is_demo?: boolean }; created_at: string;
  reply_count: number; reply_total: number;
  replies: Array<{
    id: number; parent_reply_id: number | null; body: string;
    author: { id: number | null; display_name: string; is_demo?: boolean };
    created_at: string;
    image?: { url: string; alt_text: string | null; width: number; height: number } | null;
    reactions: Record<'like' | 'insightful' | 'disagree', number>;
    viewer_reactions: Array<'like' | 'insightful' | 'disagree'>;
    viewer_bookmarked: boolean;
  }>;
  attachments: Array<{
    type: 'video' | 'issue' | 'bill' | 'politician' | 'solution' | 'source';
    reference_id: string;
    label: string | null;
    source?: { url: string; publisher: string } | null;
  }>;
  video_link?: DiscussionVideoLink | null;
  native_video?: DiscussionNativeVideo | null;
}

export interface DiscussionVideoLink {
  provider: 'youtube' | 'tiktok' | 'facebook' | 'instagram'; provider_video_id: string; canonical_url: string;
  frame_aspect?: 'landscape' | 'portrait';
  frame_ratio?: number | null;
}

export interface DiscussionNativeVideo {
  upload_id: string;
  playback_api_url: string;
  duration_seconds: number | null;
  width: number | null;
  height: number | null;
}

export interface PublicDiscussionPost {
  id: number;
  body: string;
  author: { id: number | null; display_name: string; is_demo?: boolean };
  moderation_status: 'published';
  reply_count: number;
  created_at: string;
  updated_at: string;
  attachments: Array<{
    type: 'video' | 'issue' | 'bill' | 'politician' | 'solution' | 'source';
    reference_id: string;
    label: string | null;
    source?: { url: string; publisher: string } | null;
  }>;
  video_link?: DiscussionVideoLink | null;
  native_video?: DiscussionNativeVideo | null;
  image?: { url: string; alt_text: string | null; width: number; height: number } | null;
  reactions: Record<'like' | 'insightful' | 'disagree', number>;
  viewer_reactions: Array<'like' | 'insightful' | 'disagree'>;
  viewer_bookmarked: boolean;
  viewer_is_author?: boolean;
}

export type CommunityView = 'all' | 'discussions' | 'proposals' | 'videos';

export type PublicDiscussionPage = {
  total: number;
  total_is_estimate?: boolean;
  limit: number;
  offset: number;
  next_cursor: string | null;
  has_more: boolean;
  items: PublicDiscussionPost[];
};

const COMMENT_CACHE_TTL_MS = 60_000;
type CommentCacheEntry<T> = { value: T; expiresAt: number };
type VideoCommentsResponse = { total: number; limit: number; offset: number; items: PublicDiscussionPost[] };

const discussionDetailCache = new Map<string, CommentCacheEntry<PublicDiscussionDetail>>();
const discussionDetailRequests = new Map<string, Promise<PublicDiscussionDetail>>();
const videoCommentsCache = new Map<string, CommentCacheEntry<VideoCommentsResponse>>();
const videoCommentsRequests = new Map<string, Promise<VideoCommentsResponse>>();

function commentViewerKey() {
  if (typeof window === 'undefined') return 'server';
  return getSessionCacheScope();
}

function detailCacheKey(postId: number, preview: boolean) {
  return `${commentViewerKey()}:detail:${postId}:${preview ? 'preview' : 'full'}`;
}

function videoCommentsCacheKey(videoId: string, preview: boolean) {
  return `${commentViewerKey()}:video:${videoId}:${preview ? 'preview' : 'full'}`;
}

function freshCacheValue<T>(entry?: CommentCacheEntry<T>) {
  if (!entry || entry.expiresAt <= Date.now()) return null;
  return entry.value;
}

export function getCachedPublicDiscussion(postId: number) {
  return freshCacheValue(discussionDetailCache.get(detailCacheKey(postId, false)))
    || freshCacheValue(discussionDetailCache.get(detailCacheKey(postId, true)));
}

export function getCachedVideoComments(videoId: string) {
  return freshCacheValue(videoCommentsCache.get(videoCommentsCacheKey(videoId, false)))
    || freshCacheValue(videoCommentsCache.get(videoCommentsCacheKey(videoId, true)));
}

export function invalidatePublicDiscussion(postId: number) {
  const marker = `:detail:${postId}:`;
  for (const key of discussionDetailCache.keys()) if (key.includes(marker)) discussionDetailCache.delete(key);
  for (const key of discussionDetailRequests.keys()) if (key.includes(marker)) discussionDetailRequests.delete(key);
}

export function invalidateVideoComments(videoId: string) {
  const marker = `:video:${videoId}:`;
  for (const key of videoCommentsCache.keys()) if (key.includes(marker)) videoCommentsCache.delete(key);
  for (const key of videoCommentsRequests.keys()) if (key.includes(marker)) videoCommentsRequests.delete(key);
}

export function fetchPublicDiscussions(issueSlug?: string, videoId?: string, offset = 0, limit = 20, content: CommunityView = 'all', signal?: AbortSignal, following = false, authorId?: number, cursor?: string | null) {
  return apiFetch<PublicDiscussionPage>('/discussions', { params: { ...(issueSlug ? { issue_slug: issueSlug } : {}), ...(videoId ? { video_id: videoId } : {}), ...(content !== 'all' ? { content } : {}), ...(following ? { following: 1 } : {}), ...(authorId ? { author_id: authorId } : {}), ...(cursor ? { cursor } : { offset }), limit }, signal })
    .then((page) => ({
      ...page,
      total_is_estimate: page.total_is_estimate ?? false,
      next_cursor: page.next_cursor ?? null,
      has_more: page.has_more ?? page.items.length < page.total,
    }));
}

export type DiscussionContinuation = {
  reviewed_videos: Array<{
    video_id: string; creator_label: string; caption: string; transcript: string | null;
    delivery: { provider: string | null; provider_video_id: string | null; canonical_url: string } | null;
    source: { url: string; publisher: string }; issue: { slug: string; title: string };
  }>;
  agenda: Array<{ slug: string; title: string; summary: string | null; priority_note: string; bill_count: number }>;
  bills: Array<{ bill_id: string; title: string | null; latest_action_text: string | null; latest_action_date: string | null }>;
  bill_total: number;
};

export function fetchDiscussionContinuation() {
  return apiFetch<DiscussionContinuation>('/discussions/continuation');
}

export function fetchPublicDiscussion(postId: number, preview = false, force = false) {
  const key = detailCacheKey(postId, preview);
  const pending = discussionDetailRequests.get(key);
  if (pending) return pending;
  if (!force) {
    const cached = freshCacheValue(discussionDetailCache.get(key));
    if (cached) return Promise.resolve(cached);
  }
  const request = apiFetch<PublicDiscussionDetail>(`/discussions/${postId}`, {
    cache: 'no-store',
    ...(preview ? { params: { reply_limit: 3, reply_order: 'recent' } } : {}),
  }).then((value) => {
    const entry = { value, expiresAt: Date.now() + COMMENT_CACHE_TTL_MS };
    if (discussionDetailRequests.get(key) !== request) return value;
    discussionDetailCache.set(key, entry);
    // The full thread is oldest first. Only a complete page can supply the newest replies.
    if (!preview && value.replies.length === value.reply_total) {
      discussionDetailCache.set(detailCacheKey(postId, true), {
        ...entry, value: { ...value, replies: value.replies.slice(-3).reverse() },
      });
    }
    return value;
  }).finally(() => {
    if (discussionDetailRequests.get(key) === request) discussionDetailRequests.delete(key);
  });
  discussionDetailRequests.set(key, request);
  return request;
}

export interface LinkCheck { duplicate: boolean; post_id: number | null }

export function checkDiscussionLink(url: string, signal: AbortSignal) {
  return apiFetch<LinkCheck>('/discussions/check-link', {
    method: 'POST', body: { video_url: url }, signal,
  });
}

export function createDiscussion(data: { body: string; video_url?: string; link_url?: string; issue_slug?: string }) {
  return apiFetch<{ id: number; moderation_status: 'pending' | 'published'; message: string; content_kind?: 'post' | 'video' }>('/discussions', { method: 'POST', body: data });
}

export interface AgendaProposal {
  id: number;
  slug: string;
  title: string;
  summary: string;
  status: 'proposed' | 'approved' | 'merged' | 'rejected';
  support_count: number;
  viewer_supports: boolean;
  author: { id: number | null; display_name: string };
  source_post: { id: number; body: string; created_at: string } | null;
  approved_issue_slug: string | null;
  duplicate_of_id: number | null;
  review_note: string | null;
  reviewed_by_user_id?: number | null;
  reviewed_at?: string | null;
  created_at: string;
  updated_at: string;
  existing?: boolean;
}

export function createAgendaProposal(data: { title: string; summary: string; source_post_id: number }) {
  return apiFetch<AgendaProposal>('/agenda-proposals', { method: 'POST', body: data });
}

export function fetchAgendaProposal(slug: string) {
  return apiFetch<AgendaProposal>(`/agenda-proposals/${encodeURIComponent(slug)}`, { cache: 'no-store' });
}

export function fetchAgendaProposals(status: AgendaProposal['status'] | 'all' = 'proposed') {
  return apiFetch<{ total: number; limit: number; offset: number; items: AgendaProposal[] }>('/agenda-proposals', { params: { status } });
}

export function updateAgendaProposalSupport(slug: string, active: boolean) {
  return apiFetch<AgendaProposal>(`/agenda-proposals/${encodeURIComponent(slug)}/support`, { method: 'PUT', body: { active } });
}

export interface AgendaMergeTarget {
  slug: string;
  title: string;
}

export function fetchAgendaProposalReviewQueue() {
  return apiFetch<{ items: AgendaProposal[]; merge_targets: AgendaMergeTarget[] }>(
    '/agenda-proposals/admin/review-queue',
    { cache: 'no-store' },
  );
}

export function reviewAgendaProposal(
  slug: string,
  data: {
    decision: 'approved' | 'merged' | 'rejected';
    review_note: string;
    target_issue_slug?: string;
  },
) {
  return apiFetch<AgendaProposal>(
    `/agenda-proposals/admin/${encodeURIComponent(slug)}/review`,
    { method: 'POST', body: data },
  );
}


export function updateDiscussionPost(postId: number, data: { body: string; issue_slug?: string }) {
  return apiFetch<PublicDiscussionPost>(`/discussions/${postId}`, { method: 'PATCH', body: data });
}

export function deleteDiscussionPost(postId: number) {
  return apiFetch<{ status: 'deleted' }>(`/discussions/${postId}`, { method: 'DELETE' });
}

function imageFileToBase64(file: File) {
  return new Promise<string>((resolve, reject) => {
    const reader = new FileReader();
    reader.addEventListener('load', () => {
      const value = String(reader.result || '');
      const marker = value.indexOf(',');
      if (marker < 0) reject(new Error('The selected image could not be read.'));
      else resolve(value.slice(marker + 1));
    });
    reader.addEventListener('error', () => reject(new Error('The selected image could not be read.')));
    reader.readAsDataURL(file);
  });
}

export async function createImageDiscussion(data: { file: File; body: string; issue_slug: string; alt_text?: string }) {
  if (data.file.size > 8 * 1024 * 1024) throw new Error('Image exceeds the 8 MB upload limit.');
  if (!['image/jpeg', 'image/png', 'image/webp'].includes(data.file.type)) throw new Error('Choose a JPEG, PNG, or WebP image.');
  const image_base64 = await imageFileToBase64(data.file);
  return apiFetch<{ id: number; moderation_status: 'published'; message: string }>('/discussions/images', {
    method: 'POST',
    body: {
      body: data.body,
      issue_slug: data.issue_slug,
      alt_text: data.alt_text || '',
      content_type: data.file.type,
      image_base64,
    },
  });
}

export interface DiscussionLinkSuggestion {
  description?: string | null;
  provider: 'youtube' | 'tiktok' | 'facebook' | 'instagram';
  canonical_url: string;
  suggested_issue: { slug: string; title: string; score: number } | null;
  alternatives: Array<{ slug: string; title: string; score: number }>;
  confidence: 'low' | 'medium' | 'high';
  metadata_available: boolean;
}

export async function uploadVideoSummaryFallback(postId: number, file: File) {
  if (file.size > 250 * 1024 * 1024) throw new Error('Video exceeds the 250 MB transcription limit.');
  const allowed = ['video/mp4', 'video/webm', 'video/quicktime', 'audio/mpeg', 'audio/mp4', 'audio/wav', 'audio/x-wav'];
  if (!allowed.includes(file.type)) throw new Error('Choose an MP4, MOV, WebM, MP3, M4A, or WAV file.');
  const form = new FormData();
  form.append('file', file);
  const raw = `${BASE}/discussions/${encodeURIComponent(postId)}/video-summary-upload`;
  const origin = typeof window !== 'undefined' ? window.location.origin : 'http://localhost';
  const token = getAccessToken();
  const response = await fetch(new URL(raw, origin).toString(), {
    credentials: 'include',
    method: 'POST',
    headers: token ? { Authorization: `Bearer ${token}` } : {},
    body: form,
  });
  if (!response.ok) {
    const payload = await response.json().catch(() => ({ detail: response.statusText }));
    throw new Error(payload.detail || response.statusText);
  }
  return response.json() as Promise<{ status: 'queued' }>;
}

export function suggestDiscussionIssue(videoUrl: string, describe = false) {
  return apiFetch<DiscussionLinkSuggestion>('/discussions/link-suggestion', {
    method: 'POST', body: { video_url: videoUrl, ...(describe ? { describe } : {}) },
  });
}

export function fetchVideoComments(videoId: string, preview = false, force = false) {
  const key = videoCommentsCacheKey(videoId, preview);
  const pending = videoCommentsRequests.get(key);
  if (pending) return pending;
  if (!force) {
    const cached = preview ? getCachedVideoComments(videoId) : freshCacheValue(videoCommentsCache.get(key));
    if (cached) return Promise.resolve(cached);
  }
  const request = apiFetch<VideoCommentsResponse>(`/discussions/videos/${encodeURIComponent(videoId)}`, {
    cache: 'no-store',
    ...(preview ? { params: { limit: 3 } } : {}),
  }).then((value) => {
    const entry = { value, expiresAt: Date.now() + COMMENT_CACHE_TTL_MS };
    if (videoCommentsRequests.get(key) !== request) return value;
    videoCommentsCache.set(key, entry);
    if (!preview) videoCommentsCache.set(videoCommentsCacheKey(videoId, true), entry);
    return value;
  }).finally(() => {
    if (videoCommentsRequests.get(key) === request) videoCommentsRequests.delete(key);
  });
  videoCommentsRequests.set(key, request);
  return request;
}

type CommentImage = { file: File; altText?: string };

async function commentPayload(body: string, image?: CommentImage) {
  if (!image) return { body };
  if (image.file.size > 8 * 1024 * 1024) throw new Error('Image exceeds the 8 MB upload limit.');
  if (!['image/jpeg', 'image/png', 'image/webp'].includes(image.file.type)) throw new Error('Choose a JPEG, PNG, or WebP image.');
  return {
    body,
    image_base64: await imageFileToBase64(image.file),
    image_content_type: image.file.type,
    image_alt_text: image.altText || '',
  };
}

export async function createVideoComment(videoId: string, body: string, image?: CommentImage) {
  const result = await apiFetch<{ id: number; moderation_status: 'published'; message: string }>(`/discussions/videos/${encodeURIComponent(videoId)}/comments`, { method: 'POST', body: await commentPayload(body, image) });
  invalidateVideoComments(videoId);
  const communityPostId = /^community-([1-9][0-9]*)$/.exec(videoId)?.[1];
  if (communityPostId) invalidatePublicDiscussion(Number(communityPostId));
  return result;
}

export async function createDiscussionReply(postId: number, body: string, parentReplyId?: number, image?: CommentImage) {
  const result = await apiFetch<{ id: number; post_id: number; moderation_status: 'published' }>(`/discussions/${postId}/replies`, {
    method: 'POST',
    body: { ...(await commentPayload(body, image)), ...(parentReplyId ? { parent_reply_id: parentReplyId } : {}) },
  });
  invalidatePublicDiscussion(postId);
  return result;
}

export interface RepresentativeActOptions {
  representative: { person_id: string; display_name: string; chamber: string; state: string; party: string };
  contacts: Array<{
    id: number; office_type: 'washington' | 'district' | 'state' | 'contact_form' | 'meeting_request'; label: string;
    phone: string | null; contact_url: string | null; address: string | null;
    source: { publisher: string; url: string }; verification_status: 'verified';
    retrieved_at: string; verified_at: string;
  }>;
  fallback: {
    label: string; phone: string;
    official_directory: { label: string; url: string; publisher: string };
    source: { publisher: string; url: string };
  };
  message_policy: { auto_send: false; delivery_claimed: false; instructions: string };
}

export function fetchRepresentativeActOptions(personId: string) {
  return apiFetch<RepresentativeActOptions>(`/act/representatives/${encodeURIComponent(personId)}`);
}

export function saveActReceipt(data: {
  idempotency_key: string;
  action_kind: 'call' | 'message' | 'follow' | 'event' | 'petition' | 'circle' | 'public_comment';
  target_type: 'video' | 'discussion' | 'issue' | 'bill' | 'vote' | 'representative' | 'solution' | 'activity' | 'circle';
  target_id: string;
  representative_id?: string;
  status: 'prepared' | 'opened' | 'user_confirmed_submitted' | 'response_received' | 'attended' | 'completed' | 'cancelled';
  private_note?: string;
  allow_aggregate?: boolean;
}) {
  return apiFetch<{ id: number; status: string; allow_aggregate: boolean }>(`/act/receipts/${encodeURIComponent(data.idempotency_key)}`, { method: 'PUT', body: data });
}

export interface PublicActionCircle {
  id: number; name: string; objective: string; description: string;
  target_type: string; target_id: string; geography: string | null;
  location_precision: string; membership_mode: 'open' | 'approval';
  conduct_rules: string; completion_condition: string;
  moderation_status: 'published' | 'completed'; member_count: number;
  viewer_membership_status: string | null; created_at: string;
}

export interface PublicCivicActivity {
  id: number; circle_id: number | null; title: string; description: string;
  host_type: 'official' | 'organization' | 'community'; format: 'in_person' | 'online' | 'hybrid';
  starts_at: string; ends_at: string | null; timezone: string;
  public_location: string | null; public_url: string | null;
  accessibility: string | null; capacity: number | null;
}

export function fetchActionCircles(targetType?: string, targetId?: string) {
  return apiFetch<{ items: PublicActionCircle[] }>('/act/circles', { params: {
    ...(targetType ? { target_type: targetType } : {}),
    ...(targetId ? { target_id: targetId } : {}),
  } });
}

export function joinActionCircle(circleId: number) {
  return apiFetch<{ status: 'active' | 'pending'; member_count_is_public: true; member_identity_is_public: false }>(`/act/circles/${circleId}/membership`, { method: 'PUT' });
}

export function fetchCivicActivities() {
  return apiFetch<{ items: PublicCivicActivity[] }>('/act/activities');
}

export function rsvpCivicActivity(activityId: number) {
  return apiFetch<{ status: 'going'; attendee_identity_is_public: false }>(`/act/activities/${activityId}/rsvp`, { method: 'PUT' });
}

export type PetitionStatus = 'open' | 'delivered' | 'response_received' | 'won' | 'partially_won' | 'closed';

export interface PublicPetition {
  id: number;
  title: string;
  summary: string;
  description: string;
  requested_action: string;
  target_name: string;
  target_kind: 'official' | 'agency' | 'government_body' | 'institution' | 'company' | 'other';
  target_url: string | null;
  issue_slug: string | null;
  geography: string | null;
  scope: 'local' | 'state' | 'federal' | 'national';
  signature_goal: number;
  signature_count: number;
  organizer_count: number;
  deadline: string | null;
  video_url: string | null;
  status: PetitionStatus;
  moderation_status: 'pending' | 'published' | 'hidden';
  organizer: { display_name: string };
  viewer_signed: boolean;
  viewer_organizer_status: string | null;
  viewer_can_manage: boolean;
  viewer_can_manage_organizers: boolean;
  delivered_at: string | null;
  closed_at: string | null;
  created_at: string;
  updated_at: string;
  signature_policy: {
    verified_account_required: true;
    signer_identities_public: false;
    official_filing_signature: false;
    notice: string;
  };
  updates?: Array<{ id: number; kind: 'organizer_update' | 'delivery' | 'response' | 'outcome'; title: string; body: string; evidence_url: string | null; created_at: string }>;
  organizer_memberships?: Array<{ user_id: number; display_name: string; status: 'pending' | 'active'; created_at: string }>;
}

export type PetitionCreateInput = {
  title: string;
  summary: string;
  description: string;
  requested_action: string;
  target_name: string;
  target_kind: PublicPetition['target_kind'];
  target_url?: string;
  issue_slug?: string;
  geography?: string;
  scope: PublicPetition['scope'];
  signature_goal: number;
  deadline?: string;
  video_url?: string;
};

export type PetitionClarification = { question: string; answer: string };

export type PetitionIdeaAnalysis = {
  scope: PetitionCreateInput['scope'];
  geography: string | null;
  issue_slug: string | null;
  decision_makers: Array<'lawmakers' | 'agency' | 'local_officials' | 'organization' | 'unsure'>;
  primary_decision_maker: 'lawmakers' | 'agency' | 'local_officials' | 'organization' | 'unsure';
  audiences: Array<'everyone' | 'workers' | 'families' | 'young_people' | 'patients' | 'local_community'>;
  reasons: Array<'fairness' | 'jobs' | 'health' | 'rights' | 'environment' | 'community'>;
  tone: 'respectful' | 'urgent' | 'firm';
  confidence: 'low' | 'medium' | 'high';
  rationale: string;
  clarification_questions: string[];
  source: 'ai' | 'fallback';
};

export async function fetchPetitions(params?: { q?: string; issue_slug?: string; status?: PetitionStatus }, signal?: AbortSignal) {
  const search = (timeoutMs: number) => apiFetch<{ enabled: true; total: number; items: PublicPetition[] }>(
    '/act/petitions', { params: params || {}, signal, timeoutMs },
  );
  try {
    return await search(10_000);
  } catch (error) {
    if (!(error instanceof RequestTimeoutError) || signal?.aborted) throw error;
    return search(20_000);
  }
}

export function fetchPetition(petitionId: number) {
  return apiFetch<PublicPetition>(`/act/petitions/${petitionId}`);
}

export function createPetition(data: PetitionCreateInput) {
  return apiFetch<{ id: number; moderation_status: 'pending'; message: string }>('/act/petitions', { method: 'POST', body: data });
}

export function analyzePetitionIdea(idea: string, clarifications: PetitionClarification[] = []) {
  return apiFetch<PetitionIdeaAnalysis>('/act/petitions/analyze', {
    method: 'POST',
    body: { idea, clarifications },
  });
}

export function setPetitionSignature(petitionId: number, signed: boolean) {
  return signed
    ? apiFetch<{ signed: true; signature_count: number; signer_identity_public: false }>(`/act/petitions/${petitionId}/signature`, { method: 'PUT', body: { display_publicly: false } })
    : apiFetch<void>(`/act/petitions/${petitionId}/signature`, { method: 'DELETE' });
}

export function joinPetitionOrganizers(petitionId: number) {
  return apiFetch<{ status: string; organizer_identity_public: false }>(`/act/petitions/${petitionId}/organizer-membership`, { method: 'PUT' });
}

export function decidePetitionOrganizerMembership(petitionId: number, userId: number, status: 'active' | 'declined' | 'removed') {
  return apiFetch<{ user_id: number; status: string }>(`/act/petitions/${petitionId}/organizer-memberships/${userId}`, { method: 'PATCH', body: { status } });
}

export function createPetitionUpdate(petitionId: number, data: {
  kind: 'organizer_update' | 'delivery' | 'response' | 'outcome';
  title: string;
  body: string;
  evidence_url?: string;
  petition_status?: PetitionStatus;
}) {
  return apiFetch<{ id: number; status: PetitionStatus; message: string }>(`/act/petitions/${petitionId}/updates`, { method: 'POST', body: data });
}

export type ElectionLocation = {
  name: string | null;
  address: Record<string, string>;
  polling_hours: string | null;
  start_date: string | null;
  end_date: string | null;
  notes: string | null;
  sources: Array<{ name: string; official: boolean }>;
};

export type ElectionLookup = {
  election: { id: string; name: string; election_day: string | null };
  mail_only: boolean;
  polling_locations: ElectionLocation[];
  early_vote_sites: ElectionLocation[];
  drop_off_locations: ElectionLocation[];
  contests: Array<{
    type: string | null; office: string; district: string | null;
    candidates: Array<{ name: string; party: string | null; candidate_url: string | null; forecast_key: string }>;
    forecast_token: string | null;
    referendum_url: string | null;
    sources: Array<{ name: string; official: boolean }>;
  }>;
  election_authorities: Array<{
    region: string; name: string; election_info_url: string | null;
    registration_url: string | null; registration_status_url: string | null;
    voting_location_url: string | null; ballot_info_url: string | null;
  }>;
  privacy: { address_retained: false; registration_status_collected: false; ballot_choices_collected: false };
};

export function fetchUpcomingElections(state?: string) {
  return apiFetch<{
    items: Array<{
      id: string; name: string; election_day: string | null; division_id: string | null;
      description: string | null; registration_deadline: string | null;
      source: { name: string; url: string; kind: 'public_api' | 'official_calendar' };
    }>;
    availability?: { status: 'available' | 'stale'; fetched_at: string; refresh_after: string };
    source?: { name: string; official_only: true };
  }>('/elections', { params: state ? { state } : {} });
}

export function lookupElectionInformation(address: string, electionId?: string) {
  return apiFetch<ElectionLookup>('/elections/lookup', {
    method: 'POST', body: { address, ...(electionId ? { election_id: electionId } : {}) },
  });
}

export type ActModerationItem = {
  kind: 'circle' | 'activity' | 'petition'; id: number; moderation_status: string;
  organizer: { display_name: string }; created_at: string; updated_at: string;
  name?: string; title?: string; objective?: string; description: string;
  target_type?: string; target_id?: string; geography?: string | null;
  membership_mode?: string; conduct_rules?: string; completion_condition?: string;
  circle_id?: number | null; host_type?: string; format?: string; starts_at?: string;
  ends_at?: string | null; timezone?: string; public_location?: string | null;
  public_url?: string | null; accessibility?: string | null; capacity?: number | null;
  summary?: string; requested_action?: string; target_name?: string; target_kind?: string;
  target_url?: string | null; issue_slug?: string | null; scope?: string;
  signature_goal?: number; signature_count?: number; organizer_count?: number;
  deadline?: string | null; video_url?: string | null; status?: string;
};

export function fetchActModerationQueue(status = 'pending') {
  return apiFetch<{ total: number; counts: { circles: number; activities: number; petitions: number }; items: ActModerationItem[] }>('/act/admin/moderation', { params: { status } });
}

export function moderateActItem(item: ActModerationItem, status: string, reason: string) {
  const collection = item.kind === 'circle' ? 'circles' : item.kind === 'petition' ? 'petitions' : 'activities';
  return apiFetch<ActModerationItem>(`/act/admin/${collection}/${item.id}`, { method: 'PATCH', body: { status, reason } });
}

export type DiscussionReaction = 'like' | 'insightful' | 'disagree';

export function setDiscussionReaction(postId: number, reaction: DiscussionReaction, enabled: boolean) {
  return apiFetch<{ reaction: DiscussionReaction; enabled: boolean; reactions: PublicDiscussionPost['reactions'] }>(`/discussions/${postId}/reactions/${reaction}`, { method: enabled ? 'PUT' : 'DELETE' });
}

export function setDiscussionBookmark(postId: number, bookmarked: boolean) {
  return apiFetch<{ bookmarked: boolean }>(`/discussions/${postId}/bookmark`, { method: bookmarked ? 'PUT' : 'DELETE' });
}

export function setDiscussionReplyReaction(replyId: number, reaction: DiscussionReaction, enabled: boolean) {
  return apiFetch<{ reaction: DiscussionReaction; enabled: boolean; reactions: PublicDiscussionPost['reactions'] }>(`/discussions/replies/${replyId}/reactions/${reaction}`, { method: enabled ? 'PUT' : 'DELETE' });
}

export function setDiscussionReplyBookmark(replyId: number, bookmarked: boolean) {
  return apiFetch<{ bookmarked: boolean }>(`/discussions/replies/${replyId}/bookmark`, { method: bookmarked ? 'PUT' : 'DELETE' });
}

export function getDiscussionUserFollow(userId: number) {
  return apiFetch<{ following: boolean }>(`/discussions/users/${userId}/follow`);
}

export function setDiscussionUserFollow(userId: number, following: boolean) {
  return apiFetch<{ following: boolean }>(`/discussions/users/${userId}/follow`, { method: following ? 'PUT' : 'DELETE' });
}

export function reportDiscussionPost(postId: number, reason: string, details?: string) {
  return apiFetch<{ status: 'received' }>('/discussions/reports', { method: 'POST', body: { target_type: 'post', target_id: postId, reason, ...(details ? { details } : {}) } });
}

// Badges

export interface BadgeItem {
  slug: string;
  name: string;
  description: string;
  icon: string;
  category: string;
  threshold: number;
  level: number;
}

export interface UserBadgeItem {
  badge_slug: string;
  badge_name: string;
  badge_icon: string;
  badge_category: string;
  earned_at: string;
  progress_count: number;
}

export function fetchBadges() {
  return apiFetch<{ total: number; items: BadgeItem[] }>('/civic/badges');
}

export function fetchMyBadges() {
  return apiFetch<{ total: number; items: UserBadgeItem[] }>('/civic/badges/mine');
}

// Verification

export function fetchVerificationStatus() {
  return apiFetch<{ level: number; level_label: string; verified_zip: string | null; verified_state: string | null }>('/civic/verification');
}

export function verifyResidence(zipCode: string) {
  return apiFetch<{ level: number; state: string; zip: string; message: string }>('/civic/verify/residence', { method: 'POST', body: { zip_code: zipCode } });
}











