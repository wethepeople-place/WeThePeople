import { ArrowRight, BriefcaseBusiness, ExternalLink, Image as ImageIcon, LoaderCircle, Mail, Play, SlidersHorizontal, SquarePen, Video as VideoIcon, Vote, Zap } from 'lucide-react';
import { Fragment, type ReactNode, useCallback, useEffect, useId, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { Link, useLocation, useNavigate, useNavigationType, useParams } from 'react-router-dom';

import { getApiBaseUrl } from '../api/client';
import { fetchSeenFeedKeys, recordSeenFeedKeys, SEEN_FEED_VISIBLE_MS } from '../api/feedImpressions';
import { fetchPublicDiscussion, fetchPublicDiscussions, type PublicDiscussionPost } from '../api/civic';
import { DEFAULT_FEED_PREFERENCES, GOVERNMENT_FEED_TYPES, fetchFeedPreferences, fetchGovernmentFeed, fetchGovernmentFeedEvent, interleaveOfficialUpdates, setGovernmentFeedBookmark, setGovernmentFeedReaction, updateFeedPreferences, type FeedPreferences, type GovernmentFeedEvent, type GovernmentFeedType } from '../api/governmentFeed';
import CommunityFeedPost from '../components/CommunityFeedPost';
import FacebookVideoPlayer from '../components/FacebookVideoPlayer';
import FeedActionBar from '../components/FeedActionBar';
import FeedCommentPreview from '../components/FeedCommentPreview';
import FeedPreferencesPanel, { readGuestFeedPreferences, writeGuestFeedPreferences } from '../components/FeedPreferencesPanel';
import FeedTopicPicker from '../components/FeedTopicPicker';
import PostCommentsPanel from '../components/PostCommentsPanel';
import PostComposerModal, { type ComposerAction, type PublishedPostKind } from '../components/PostComposerModal';
import PostOptionsMenu from '../components/PostOptionsMenu';
import UserFollowButton from '../components/UserFollowButton';
import OfficialFeedCard from '../components/OfficialFeedCard';
import OfficialCommentsPanel from '../components/OfficialCommentsPanel';
import VideoCommentsPanel from '../components/VideoCommentsPanel';
import { useAuth } from '../contexts/AuthContext';
import { newMessagePath } from '../api/messages';
import { getOfficialEmbedUrl, usesPortraitVideoFrame } from '../features/watch/providers';
import useReducedData from '../hooks/useReducedData';
import useStableFeedScroll from '../hooks/useStableFeedScroll';
import { actPetitionSearchPath } from '../lib/petitionSearch';

type Delivery = {
  mode: 'official_embed' | 'hosted_video' | 'link_out'; provider: string | null;
  provider_video_id: string | null; canonical_url: string; source_label: string | null;
  frame_aspect?: 'landscape' | 'portrait' | null; poster_url?: string | null; development_only: boolean;
};

type Accessibility = {
  text_kind: 'overview' | 'transcript'; official_transcript_url: string;
  official_transcript_label: string; overview_points?: string[]; development_only: boolean;
};

type Video = {
  video_id: string; content_origin?: 'reviewed' | 'community'; creator_label: string; creator_user_id?: number | null; caption: string; transcript: string | null;
  media_url: string; published_at: string; delivery: Delivery | null; accessibility: Accessibility | null;
  source: { url: string; publisher: string }; issue: { slug: string; title: string };
  bills: Array<{ bill_id: string; title: string | null }>;
  discussion_post_id: number | null; like_count: number; dislike_count: number; discussion_count: number; liked: boolean; disliked: boolean; saved: boolean;
  viewer_is_author?: boolean;
  summary_points: string[];
  summary_status: 'pending' | 'processing' | 'ready' | 'unavailable';
};

type Feed = { videos: Video[]; next_cursor: string | null; has_more: boolean };
type Topic = { slug: string; title: string };
type AgendaFallback = { kind: 'agenda'; key: string; slug: string; title: string; summary: string | null; evidenceNote: string | null; billCount: number };
type BillFallback = { kind: 'bill'; key: string; billId: string; title: string; latestAction: string | null; latestActionDate: string | null };
type CivicFallback = AgendaFallback | BillFallback;
type OrganicFeedEntry =
  | { kind: 'post'; time: number; item: PublicDiscussionPost }
  | { kind: 'video'; time: number; item: Video };
type OfficialFeedEntry = { kind: 'government'; time: number; item: GovernmentFeedEvent };
type MixedFeedEntry = OrganicFeedEntry | OfficialFeedEntry;

const VIDEO_PAGE_SIZE = 6;
const COMMUNITY_PAGE_SIZE = 4;
const GOVERNMENT_PAGE_SIZE = 6;
const CIVIC_PAGE_SIZE = 10;
const CONTINUATION_TIMEOUT_MS = 12_000;
const SEEN_FEED_STORAGE_PREFIX = 'wtp-feed-seen-v1:';
const FEED_SCROLL_STORAGE_PREFIX = 'wtp-feed-scroll-v1:';
const FEED_SESSION_MARKER = 'wtp-feed-session-active-v1';
const FEED_SCROLL_TTL_MS = 15 * 60 * 1000;
const MAX_SEEN_FEED_ITEMS = 1500;
export const SEEN_VISIBILITY_DELAY_MS = SEEN_FEED_VISIBLE_MS;
const DEVELOPMENT_EMBED_AUTHORIZED = import.meta.env.DEV && import.meta.env.VITE_ENABLE_DEVELOPMENT_WATCH_EMBED === 'true';

type FeedScrollState = { y: number; anchorKey: string; anchorOffset: number; savedAt: number };

export function prioritizeUnseenEntries<T>(entries: T[], seen: ReadonlySet<string>, keyFor: (entry: T) => string) {
  const unseen: T[] = [];
  const previouslySeen: T[] = [];
  entries.forEach((entry) => (seen.has(keyFor(entry)) ? previouslySeen : unseen).push(entry));
  return [...unseen, ...previouslySeen];
}

function feedEntryKey(entry: MixedFeedEntry) {
  if (entry.kind === 'video') return `video:${entry.item.video_id}`;
  return `${entry.kind}:${entry.item.id}`;
}

function feedNodeKey(node: HTMLElement) {
  if (node.dataset.feedPostId) return `post:${node.dataset.feedPostId}`;
  if (node.dataset.videoId) return `video:${node.dataset.videoId}`;
  if (node.dataset.officialEventId) return `government:${node.dataset.officialEventId}`;
  return '';
}

function readSeenFeedKeys(storageKey: string) {
  try {
    const stored = JSON.parse(window.localStorage.getItem(storageKey) || '[]');
    return new Set<string>(Array.isArray(stored) ? stored.filter((value): value is string => typeof value === 'string') : []);
  } catch { return new Set<string>(); }
}

function persistSeenFeedKeys(storageKey: string, seen: ReadonlySet<string>) {
  try { window.localStorage.setItem(storageKey, JSON.stringify(Array.from(seen).slice(-MAX_SEEN_FEED_ITEMS))); } catch { /* Storage can be unavailable in private browsing. */ }
}

export function shouldRestoreFeedScroll(navigationType: string, historyIndex: number, performanceType: string, sessionActive: boolean) {
  return navigationType === 'POP'
    && performanceType !== 'reload'
    && (performanceType === 'back_forward' || (sessionActive && historyIndex > 0));
}

function performanceNavigationType() {
  const [entry] = typeof performance === 'undefined' ? [] : performance.getEntriesByType('navigation') as PerformanceNavigationTiming[];
  return entry?.type || 'navigate';
}

function hasFeedSessionMarker() {
  try { return window.sessionStorage.getItem(FEED_SESSION_MARKER) === '1'; } catch { return false; }
}

function readFeedScrollState(storageKey: string, restoreAllowed = true): FeedScrollState | null {
  if (!restoreAllowed) return null;
  try {
    const stored = JSON.parse(window.sessionStorage.getItem(storageKey) || 'null') as Partial<FeedScrollState> | null;
    window.sessionStorage.removeItem(storageKey);
    if (!stored || !Number.isFinite(stored.y) || !Number.isFinite(stored.anchorOffset) || !Number.isFinite(stored.savedAt)) return null;
    if (Date.now() - Number(stored.savedAt) > FEED_SCROLL_TTL_MS) return null;
    return { y: Math.max(0, Number(stored.y)), anchorKey: typeof stored.anchorKey === 'string' ? stored.anchorKey : '', anchorOffset: Number(stored.anchorOffset), savedAt: Number(stored.savedAt) };
  } catch { return null; }
}

function saveFeedScrollState(storageKey: string) {
  const cards = Array.from(document.querySelectorAll<HTMLElement>('[data-feed-post-id], [data-video-id], [data-official-event-id]'));
  const anchor = cards.find((node) => node.getBoundingClientRect().bottom > 72) || cards[0];
  const state: FeedScrollState = {
    y: Math.max(window.scrollY, document.documentElement.scrollTop, document.body.scrollTop),
    anchorKey: anchor ? feedNodeKey(anchor) : '',
    anchorOffset: anchor?.getBoundingClientRect().top ?? 0,
    savedAt: Date.now(),
  };
  try { window.sessionStorage.setItem(storageKey, JSON.stringify(state)); } catch { /* Session restoration is best effort. */ }
}

async function fetchFeedContinuation<T>(request: (signal: AbortSignal) => Promise<T>): Promise<T> {
  const controller = new AbortController();
  const timeout = window.setTimeout(() => controller.abort(), CONTINUATION_TIMEOUT_MS);
  try {
    return await request(controller.signal);
  } catch (reason) {
    if (controller.signal.aborted) throw new Error('Loading more posts took too long. Try again.');
    throw reason;
  } finally {
    window.clearTimeout(timeout);
  }
}

export function publishedFeedPath(postId: number, kind: PublishedPostKind) {
  return kind === 'video' ? `/watch/community-${postId}` : `/?post=${postId}`;
}

export async function reconcilePublishedFeedItem<TPost, TVideo>({
  kind,
  loadPost,
  loadVideo,
  onPost,
  onVideo,
}: {
  kind: PublishedPostKind;
  loadPost: () => Promise<TPost>;
  loadVideo: () => Promise<TVideo>;
  onPost: (post: TPost) => void;
  onVideo: (video: TVideo) => void;
}) {
  const [post, video] = await Promise.all([
    loadPost().catch(() => null),
    kind === 'video' ? loadVideo().catch(() => null) : Promise.resolve(null),
  ]);
  if (post) onPost(post);
  if (video) onVideo(video);
}

function postedDate(value: string) {
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? 'Date unavailable' : new Intl.DateTimeFormat('en-US', { month: 'short', day: 'numeric', year: 'numeric', timeZone: 'UTC' }).format(parsed);
}

function videoContentKey(item: Video) {
  const provider = item.delivery?.provider?.toLowerCase() || '';
  const providerId = item.delivery?.provider_video_id?.trim().toLowerCase() || '';
  if (provider && providerId) return `provider:${provider}:${providerId}`;
  const canonical = (item.delivery?.canonical_url || item.source.url || item.media_url || '').trim().replace(/\/$/, '').toLowerCase();
  return canonical ? `url:${canonical}` : `id:${item.video_id}`;
}

function appendUniqueVideoItems(current: Video[], incoming: Video[]) {
  const seenIds = new Set(current.map((item) => item.video_id));
  const seenContent = new Set(current.map(videoContentKey));
  const result = [...current];
  for (const item of incoming) {
    const contentKey = videoContentKey(item);
    if (seenIds.has(item.video_id) || seenContent.has(contentKey)) continue;
    seenIds.add(item.video_id);
    seenContent.add(contentKey);
    result.push(item);
  }
  return result;
}

function resetFeedScroll() {
  document.documentElement.scrollTop = 0;
  document.documentElement.scrollLeft = 0;
  document.body.scrollTop = 0;
  document.body.scrollLeft = 0;
}

function resetFeedHorizontalScroll() {
  window.scrollTo({ top: window.scrollY, left: 0, behavior: 'auto' });
  document.documentElement.scrollLeft = 0;
  document.body.scrollLeft = 0;
  const feedRoot = document.querySelector<HTMLElement>('[data-feed-scroll-root]');
  if (feedRoot && typeof feedRoot.scrollTo === 'function') feedRoot.scrollTo({ left: 0, behavior: 'auto' });
  else if (feedRoot) feedRoot.scrollLeft = 0;
}

function settleFeedHorizontalScroll() {
  resetFeedHorizontalScroll();
  let secondFrame = 0;
  const firstFrame = window.requestAnimationFrame(() => {
    resetFeedHorizontalScroll();
    secondFrame = window.requestAnimationFrame(resetFeedHorizontalScroll);
  });
  return () => {
    window.cancelAnimationFrame(firstFrame);
    if (secondFrame) window.cancelAnimationFrame(secondFrame);
  };
}

export function FeedLoadingIndicator({ ariaLabel }: { ariaLabel: string }) {
  return <div className="flex items-center justify-center gap-2 text-sm font-semibold text-[var(--color-text-2)]" role="status" aria-label={ariaLabel} aria-live="polite">
    <LoaderCircle className="h-5 w-5 animate-spin text-[#F5B800]" aria-hidden="true" />
    <span>Loading</span>
  </div>;
}

function QuickComposer({ onOpen }: { onOpen: (action?: ComposerAction) => void }) {
  return <aside className="flex w-full min-w-0 max-w-full items-center gap-1.5 overflow-hidden rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-2 shadow-[0_16px_40px_rgba(0,0,0,.10)] sm:gap-3 sm:p-3" aria-label="Create a civic post">
    <span aria-hidden="true" className="grid h-9 w-9 shrink-0 place-content-center rounded-full bg-[var(--color-surface-2)] text-sm font-bold text-[var(--color-text-1)]">I</span>
    <button type="button" onClick={() => onOpen()} className="min-h-11 min-w-0 flex-1 rounded-lg border border-[var(--color-border)] bg-[var(--color-bg)] px-4 text-left text-sm text-[var(--color-text-2)] outline-none hover:border-[var(--color-border-hover)] hover:text-[var(--color-text-1)] focus-visible:ring-2 focus-visible:ring-[#38BDF8]">Share something with the community.</button>
    <button type="button" onClick={() => onOpen('photo')} aria-label="Create an image post" className="grid h-11 w-11 shrink-0 place-items-center rounded-lg bg-[var(--color-surface-2)] text-[var(--color-text-2)] outline-none hover:text-[#A17F00] focus-visible:ring-2 focus-visible:ring-[#38BDF8]"><ImageIcon className="h-4 w-4" /></button>
    <button type="button" onClick={() => onOpen('video')} aria-label="Share a video link" className="grid h-11 w-11 shrink-0 place-items-center rounded-lg bg-[var(--color-surface-2)] text-[var(--color-text-2)] outline-none hover:text-[#A17F00] focus-visible:ring-2 focus-visible:ring-[#38BDF8]"><VideoIcon className="h-4 w-4" /></button>
  </aside>;
}

function FeedPageFrame({ children }: { children: ReactNode }) {
  const feedRef = useRef<HTMLDivElement>(null);
  useStableFeedScroll(feedRef);
  return <main className="min-h-screen w-full min-w-0 max-w-full overflow-x-clip bg-[var(--color-bg)] px-3 pb-4 pt-0 text-[var(--color-text-1)] sm:px-5 sm:pb-6 sm:pt-0" aria-label="Civic feed">
    <div ref={feedRef} data-feed-scroll-root className="mx-auto w-full min-w-0 max-w-[740px] overflow-x-clip space-y-4 sm:space-y-5">
      {children}
    </div>
  </main>;
}

function VideoActions({ item, onChange, onComments }: { item: Video; onChange: (next: Video) => void; onComments: () => void }) {
  const { isAuthenticated, authedFetch } = useAuth();
  const navigate = useNavigate();
  const [busy, setBusy] = useState<'like' | 'dislike' | 'save' | ''>('');
  const signIn = () => navigate(`/login?next=${encodeURIComponent(`/watch/${item.video_id}`)}`);
  const toggle = async (kind: 'like' | 'dislike' | 'save') => {
    if (!isAuthenticated) { signIn(); return; }
    setBusy(kind);
    try {
      const active = kind === 'like' ? !item.liked : kind === 'dislike' ? !item.disliked : !item.saved;
      const response = await authedFetch(`${getApiBaseUrl()}/videos/${encodeURIComponent(item.video_id)}/${kind}`, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ active }) });
      if (!response.ok) throw new Error(`Could not update ${kind}.`);
      onChange({ ...item, ...await response.json() });
    } finally { setBusy(''); }
  };
  return <div className="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-[#263042] pt-3">
    <div className="grid w-full grid-cols-3 gap-2"><Link to={`/issues/${item.issue.slug}`} aria-label={`View ${item.issue.title} agenda`} className="inline-flex min-h-12 min-w-0 items-center justify-center gap-1.5 rounded-lg border border-white/10 bg-white/[0.03] px-2 text-xs font-bold text-slate-200 outline-none transition hover:border-white/20 hover:bg-white/[0.07] focus-visible:ring-2 focus-visible:ring-white/50 sm:min-h-16 sm:flex-col sm:gap-1 sm:px-4 sm:text-sm"><span className="inline-flex items-center justify-center gap-1.5"><Zap className="h-4 w-4 shrink-0 fill-current" /><span>Agenda</span></span><span className="hidden w-full text-center text-[11px] font-semibold leading-tight text-slate-400 sm:line-clamp-1">{item.issue.title}</span></Link><Link to={`/issues/${item.issue.slug}#federal-jobs`} aria-label={`View ${item.issue.title} jobs`} className="inline-flex min-h-12 min-w-0 items-center justify-center gap-1.5 rounded-lg border border-white/10 bg-white/[0.03] px-2 text-xs font-bold text-slate-200 outline-none transition hover:border-white/20 hover:bg-white/[0.07] focus-visible:ring-2 focus-visible:ring-white/50 sm:min-h-16 sm:flex-col sm:gap-1 sm:px-4 sm:text-sm"><span className="inline-flex items-center justify-center gap-1.5"><BriefcaseBusiness className="h-4 w-4 shrink-0" /><span>Jobs</span></span><span className="hidden w-full text-center text-[11px] font-semibold leading-tight text-slate-400 sm:line-clamp-1">{item.issue.title}</span></Link><Link to={actPetitionSearchPath(item.issue.slug, item.issue.title)} aria-label={`Act on ${item.issue.title}`} className="group inline-flex min-h-12 min-w-0 items-center justify-center gap-1.5 rounded-lg border border-[#F5B800]/45 bg-[#F5B800]/[0.04] px-2 text-xs font-bold text-[#F8C21A] outline-none transition hover:border-[#F5B800] hover:bg-[#F5B800] hover:text-[#080E1A] focus-visible:ring-2 focus-visible:ring-[#38BDF8] active:bg-[#F5B800] active:text-[#080E1A] sm:min-h-16 sm:flex-col sm:gap-1 sm:px-4 sm:text-sm"><span className="inline-flex items-center justify-center gap-1.5"><Vote className="h-4 w-4 shrink-0" /><span>ACT</span></span><span className="hidden w-full text-center text-[11px] font-semibold leading-tight text-[#F8C21A]/70 group-hover:text-[#080E1A]/70 group-active:text-[#080E1A]/70 sm:line-clamp-1">{item.issue.title}</span></Link></div>
    <FeedActionBar contentType="video" likeCount={item.like_count} dislikeCount={item.dislike_count} commentCount={item.discussion_count} liked={item.liked} disliked={item.disliked} saved={item.saved} likeBusy={busy === 'like'} dislikeBusy={busy === 'dislike'} saveBusy={busy === 'save'} onLike={() => void toggle('like')} onDislike={() => void toggle('dislike')} onComments={onComments} onSave={() => void toggle('save')} shareUrl={`${window.location.origin}/watch/${item.video_id}`} shareTitle={item.caption} shareText={item.caption} />
  </div>;
}

function MainPoints({ item }: { item: Video }) {
  const [expanded, setExpanded] = useState(false);
  const points = item.summary_points?.length ? item.summary_points : item.accessibility?.overview_points || [];
  if (!points.length) return null;
  const visible = expanded ? points : points.slice(0, 3);

  return <section className="mt-4 rounded-lg border border-[#334155] bg-[#0D131F] p-4 text-sm text-[#DDE2F4]" aria-label="Main points">
    <h3 className="font-bold text-[#F8C21A]">Main points</h3>
    <ul className="mt-3 list-disc space-y-2 pl-5 leading-6">{visible.map((point) => <li key={point}>{point}</li>)}</ul>
    {points.length > 3 && <button type="button" className="mt-3 font-semibold text-[#F8C21A] hover:underline" onClick={() => setExpanded((value) => !value)}>{expanded ? 'Show less' : `Show ${points.length - 3} more`}</button>}
  </section>;
}

function Narrative({ item, onChange }: { item: Video; onChange: (next: Video) => void }) {
  const hasPoints = Boolean(item.summary_points?.length || item.accessibility?.overview_points?.length);
  if (item.content_origin === 'community' || hasPoints) return <MainPoints item={item} />;
  if (!item.transcript && !item.accessibility?.official_transcript_url) return null;
  return <details className="mt-4 rounded-lg border border-[#263042] bg-[#0D131F] p-3 text-sm text-[#DDE2F4]">
    <summary className="cursor-pointer font-semibold text-[#94A3B8]">Transcript</summary>
    {item.transcript && <p className="mt-3 leading-6">{item.transcript}</p>}
    {item.accessibility?.official_transcript_url && <a className="mt-3 inline-flex items-center gap-1 font-semibold text-[#F5B800]" href={item.accessibility.official_transcript_url} target="_blank" rel="noreferrer">{item.accessibility.official_transcript_label}<ExternalLink className="h-4 w-4" /></a>}
  </details>;
}

function ExpandableVideoCaption({ caption }: { caption: string }) {
  const captionId = useId();
  const captionRef = useRef<HTMLHeadingElement>(null);
  const [expanded, setExpanded] = useState(false);
  const [canExpand, setCanExpand] = useState(false);

  useLayoutEffect(() => {
    setExpanded(false);
  }, [caption]);

  useLayoutEffect(() => {
    const heading = captionRef.current;
    if (!heading || expanded) return;
    const measure = () => setCanExpand(heading.scrollHeight > heading.clientHeight + 1);
    measure();
    if (typeof ResizeObserver === 'undefined') {
      window.addEventListener('resize', measure);
      return () => window.removeEventListener('resize', measure);
    }
    const observer = new ResizeObserver(measure);
    observer.observe(heading);
    return () => observer.disconnect();
  }, [caption, expanded]);

  return <div className="relative mt-4">
    <h2
      ref={captionRef}
      id={captionId}
      className={`text-xl font-bold leading-7 sm:text-2xl ${expanded ? '' : 'line-clamp-2 sm:line-clamp-3'}`}
    >
      {caption}
    </h2>
    {canExpand && <button
      type="button"
      aria-controls={captionId}
      aria-expanded={expanded}
      onClick={() => setExpanded((value) => !value)}
      className={expanded
        ? 'mt-1 text-sm font-bold text-[#F5B800] outline-none hover:underline focus-visible:ring-2 focus-visible:ring-[#38BDF8]'
        : 'absolute bottom-0 right-0 bg-[var(--color-surface)] pl-2 text-sm font-bold leading-7 text-[#F5B800] outline-none before:absolute before:inset-y-0 before:right-full before:w-8 before:bg-gradient-to-r before:from-transparent before:to-[var(--color-surface)] hover:underline focus-visible:ring-2 focus-visible:ring-[#38BDF8] sm:text-base'}
    >
      {expanded ? 'See less' : '\u2026 See more'}
    </button>}
  </div>;
}

function VideoCard({ item, topics, active, reducedMotion, reducedData, onActive, onChange, onDeleted, onComments, onAddAgenda }: { item: Video; topics: Topic[]; active: boolean; reducedMotion: boolean; reducedData: boolean; onActive: () => void; onChange: (next: Video) => void; onDeleted: () => void; onComments: () => void; onAddAgenda: () => void }) {
  const { isAuthenticated } = useAuth();
  const nativeVideo = useRef<HTMLVideoElement>(null);
  const [mediaFailed, setMediaFailed] = useState(false);
  const [posterFailed, setPosterFailed] = useState(false);
  const [playRequested, setPlayRequested] = useState(false);
  const [manualRequested, setManualRequested] = useState(false);
  const [pageVisible, setPageVisible] = useState(() => !document.hidden);
  const delivery = item.delivery;
  const embedUrl = delivery?.mode === 'official_embed' ? getOfficialEmbedUrl(delivery) : null;
  const embedAllowed = Boolean(embedUrl && (!delivery?.development_only || DEVELOPMENT_EMBED_AUTHORIZED));
  const posterUrl = delivery?.poster_url?.startsWith('/') ? `${getApiBaseUrl()}${delivery.poster_url}` : delivery?.poster_url;
  const native = !delivery || delivery.mode === 'hosted_video';
  const isFacebook = delivery?.provider?.toLowerCase() === 'facebook';
  const isPortrait = Boolean(delivery && usesPortraitVideoFrame(delivery));
  const facebookPreviewUrl = isFacebook && delivery ? getOfficialEmbedUrl(delivery, false) : null;
  const autoplayDisabled = reducedMotion || reducedData;
  const playerAllowed = playRequested && active && pageVisible && (manualRequested || !autoplayDisabled);
  const showFacebookPreview = Boolean(embedAllowed && facebookPreviewUrl && !playRequested && !reducedData);

  useEffect(() => {
    const syncVisibility = () => setPageVisible(!document.hidden);
    document.addEventListener('visibilitychange', syncVisibility);
    return () => document.removeEventListener('visibilitychange', syncVisibility);
  }, []);

  useEffect(() => {
    if (!active) setManualRequested(false);
    if (active && pageVisible && !autoplayDisabled) setPlayRequested(true);
  }, [active, autoplayDisabled, pageVisible]);

  useEffect(() => {
    const node = nativeVideo.current;
    if (!node) return;
    if (playerAllowed && !document.hidden) void node.play().catch(() => undefined);
    else node.pause();
  }, [playerAllowed]);

  return <article data-video-id={item.video_id} className="feed-theme-card w-full min-w-0 max-w-full scroll-mt-28 overflow-hidden rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] text-[var(--color-text-1)] shadow-[0_16px_40px_rgba(0,0,0,.10)]" aria-label={`${item.creator_label}. ${item.caption}`}>
    <div className="min-w-0 max-w-full p-4 sm:p-5">
      <div className="flex min-w-0 max-w-full items-start justify-between gap-3">
        <FeedTopicPicker currentTopic={item.issue} topics={topics} onAddAgenda={onAddAgenda} />
        {item.content_origin === 'community' && item.discussion_post_id && <PostOptionsMenu
          postId={item.discussion_post_id}
          body={item.caption}
          currentTopic={item.issue}
          topics={topics}
          shareUrl={`${window.location.origin}/watch/${item.video_id}`}
          isOwner={Boolean(item.viewer_is_author)}
          hasMedia
          onChanged={(updated) => {
            const issue = updated.attachments.find((attachment) => attachment.type === 'issue');
            onChange({
              ...item,
              caption: updated.body,
              issue: issue ? { slug: issue.reference_id, title: issue.label || issue.reference_id } : item.issue,
              viewer_is_author: updated.viewer_is_author,
            });
          }}
          onDeleted={onDeleted}
        />}
      </div>
      <div className="mt-2 sm:flex sm:items-center sm:gap-2">
        <div className="flex min-w-0 items-center gap-2">
          {item.creator_user_id ? <Link to={item.viewer_is_author ? '/account' : `/members/${item.creator_user_id}`} aria-label={`View ${item.creator_label}'s profile`} className="grid h-9 w-9 shrink-0 place-content-center rounded-full bg-[#242D3F] text-sm font-bold text-[#F5B800] outline-none hover:ring-2 hover:ring-[#F5B800]/40 focus-visible:ring-2 focus-visible:ring-[#38BDF8]">{item.creator_label.slice(0, 1).toUpperCase()}</Link> : <span aria-hidden="true" className="grid h-9 w-9 shrink-0 place-content-center rounded-full bg-[#242D3F] text-sm font-bold text-[#F5B800]">{item.creator_label.slice(0, 1).toUpperCase()}</span>}
          <div className="min-w-0 flex-1">{item.creator_user_id ? <Link to={`/?author=${item.creator_user_id}&name=${encodeURIComponent(item.creator_label)}`} className="block truncate text-sm font-bold hover:text-[#F5B800] hover:underline">{item.creator_label}</Link> : <p className="truncate text-sm font-bold">{item.creator_label}</p>}<p className="text-[11px] text-[#94A3B8]">{item.content_origin === 'community' ? 'Shared a video' : 'Reviewed video'} - Posted {postedDate(item.published_at)}</p></div>
        </div>
        {item.creator_user_id && !item.viewer_is_author && <div className="ml-11 mt-2 flex flex-wrap items-center gap-1.5 sm:ml-auto sm:mt-0 sm:flex-nowrap">
          <UserFollowButton userId={item.creator_user_id} displayName={item.creator_label} />
          {isAuthenticated && <Link to={newMessagePath(item.creator_user_id, item.creator_label)} className="inline-flex min-h-10 shrink-0 items-center gap-1.5 rounded-full border border-[#475569] px-2.5 text-[11px] font-bold text-[#DDE2F4] outline-none hover:border-[#F5B800] hover:text-[#F5B800] focus-visible:ring-2 focus-visible:ring-[#38BDF8]" aria-label={`Message ${item.creator_label}`}><Mail className="h-4 w-4" /><span>Message</span></Link>}
        </div>}
      </div>
      <ExpandableVideoCaption caption={item.caption} />
      <p className="mt-1 text-xs text-[#94A3B8]">{item.source.publisher} - Original source</p>

      {delivery?.mode === 'link_out' ? <a href={delivery.canonical_url || item.source.url} target="_blank" rel="noreferrer" className="mt-4 flex min-h-28 items-center justify-center gap-2 rounded-lg border border-[#263042] bg-[#080E1A] px-5 text-center font-bold text-[#DDE2F4] outline-none hover:border-[#475569] hover:text-white focus-visible:ring-2 focus-visible:ring-[#38BDF8]">Open video at {delivery.source_label || item.source.publisher}<ExternalLink className="h-4 w-4" /></a> : <div
        data-video-autoplay-id={item.video_id}
        data-feed-autoplay-media
        data-video-layout={isPortrait ? 'portrait' : 'landscape'}
        data-feed-scroll-anchor
        className={isPortrait
          ? 'relative mx-auto mt-4 aspect-[9/16] w-full max-w-[28rem] overflow-hidden rounded-lg border border-[#263042] bg-black [contain:layout_paint] [overflow-anchor:none]'
          : 'relative mt-4 aspect-video overflow-hidden rounded-lg border border-[#263042] bg-black [contain:layout_paint] [overflow-anchor:none]'}
      >
        {showFacebookPreview ? <iframe data-facebook-preview className="absolute inset-0 h-full w-full" src={facebookPreviewUrl || undefined} title={`${item.caption} - Facebook preview`} loading="lazy" referrerPolicy="strict-origin-when-cross-origin" allow="clipboard-write; encrypted-media; picture-in-picture; web-share" allowFullScreen /> : embedAllowed && playerAllowed && !mediaFailed ? isFacebook ? <FacebookVideoPlayer canonicalUrl={delivery?.canonical_url || item.source.url} title={`${item.caption} - Facebook`} onError={() => setMediaFailed(true)} /> : <iframe className="absolute inset-0 h-full w-full" src={embedUrl || undefined} title={`${item.caption} - ${delivery?.source_label || item.source.publisher}`} loading="lazy" referrerPolicy="strict-origin-when-cross-origin" allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share" allowFullScreen onError={() => setMediaFailed(true)} /> : native && playerAllowed && !mediaFailed ? <video ref={nativeVideo} className="h-full w-full object-contain" src={item.media_url} muted playsInline controls preload={active ? 'auto' : 'metadata'} onError={() => setMediaFailed(true)} onPlay={onActive} /> : <button type="button" onClick={() => { setManualRequested(true); setPlayRequested(true); onActive(); }} className="absolute inset-0 grid h-full w-full place-items-center overflow-hidden outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-[#38BDF8]">
          {posterUrl && !posterFailed && <img src={posterUrl} alt="" loading="lazy" decoding="async" className={`absolute inset-0 h-full w-full ${isPortrait ? 'object-contain' : 'object-cover'}`} onError={() => setPosterFailed(true)} />}
          <span className="absolute inset-0 bg-black/35" />
          <span className="relative grid h-14 w-14 place-items-center rounded-full bg-[#F5B800] text-[#080E1A] shadow-xl"><Play className="h-6 w-6 fill-current" /></span>
          <span className="sr-only">Play video</span>
          {reducedData ? <span className="absolute inset-x-3 top-3 rounded-lg bg-black/80 px-3 py-2 text-center text-xs font-bold text-white">Data saver is on - press Play to load video</span> : null}
        </button>}
      </div>}

      <Narrative item={item} onChange={onChange} />
      <VideoActions item={item} onChange={onChange} onComments={onComments} />
      <FeedCommentPreview kind="video" id={item.video_id} count={item.discussion_count} onComments={onComments} />
    </div>
  </article>;
}

function CivicFallbackCard({ item }: { item: CivicFallback }) {
  if (item.kind === 'agenda') return <article data-feed-id={item.key} className="feed-theme-card w-full min-w-0 max-w-full overflow-hidden rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-5 text-[var(--color-text-1)]">
    <Link to={`/issues/${item.slug}`} className="inline-flex items-center gap-1 text-[11px] font-bold uppercase tracking-[0.08em] text-[#F5B800]">{item.title}<ArrowRight className="h-3.5 w-3.5" aria-hidden="true" /></Link>
    <h2 className="mt-3 text-xl font-bold">Civic issue briefing</h2>
    {item.summary && <p className="mt-3 leading-6 text-[#DDE2F4]">{item.summary}</p>}
    {item.evidenceNote && <p className="mt-3 rounded-lg bg-[#0D131F] p-4 text-sm leading-6 text-[#DDE2F4]">{item.evidenceNote}</p>}
    <div className="mt-4 grid w-full grid-cols-3 gap-2"><Link className="inline-flex min-h-12 min-w-0 items-center justify-center gap-1.5 rounded-lg border border-white/10 bg-white/[0.03] px-2 text-xs font-bold text-slate-200 outline-none transition hover:border-white/20 hover:bg-white/[0.07] focus-visible:ring-2 focus-visible:ring-white/50 sm:min-h-16 sm:flex-col sm:gap-1 sm:px-4 sm:text-sm" to={`/issues/${item.slug}`} aria-label={`View ${item.title} agenda`}><span className="inline-flex items-center justify-center gap-1.5"><Zap className="h-4 w-4 shrink-0 fill-current" /><span>Agenda</span></span><span className="hidden w-full text-center text-[11px] font-semibold leading-tight text-slate-400 sm:line-clamp-1">{item.title}</span></Link><Link className="inline-flex min-h-12 min-w-0 items-center justify-center gap-1.5 rounded-lg border border-white/10 bg-white/[0.03] px-2 text-xs font-bold text-slate-200 outline-none transition hover:border-white/20 hover:bg-white/[0.07] focus-visible:ring-2 focus-visible:ring-white/50 sm:min-h-16 sm:flex-col sm:gap-1 sm:px-4 sm:text-sm" to={`/issues/${item.slug}#federal-jobs`} aria-label={`View ${item.title} jobs`}><span className="inline-flex items-center justify-center gap-1.5"><BriefcaseBusiness className="h-4 w-4 shrink-0" /><span>Jobs</span></span><span className="hidden w-full text-center text-[11px] font-semibold leading-tight text-slate-400 sm:line-clamp-1">{item.title}</span></Link><Link to={actPetitionSearchPath(item.slug, item.title)} aria-label={`Act on ${item.title}`} className="group inline-flex min-h-12 min-w-0 items-center justify-center gap-1.5 rounded-lg border border-[#F5B800]/45 bg-[#F5B800]/[0.04] px-2 text-xs font-bold text-[#F8C21A] outline-none transition hover:border-[#F5B800] hover:bg-[#F5B800] hover:text-[#080E1A] focus-visible:ring-2 focus-visible:ring-[#38BDF8] active:bg-[#F5B800] active:text-[#080E1A] sm:min-h-16 sm:flex-col sm:gap-1 sm:px-4 sm:text-sm"><span className="inline-flex items-center justify-center gap-1.5"><Vote className="h-4 w-4 shrink-0" /><span>ACT</span></span><span className="hidden w-full text-center text-[11px] font-semibold leading-tight text-[#F8C21A]/70 group-hover:text-[#080E1A]/70 group-active:text-[#080E1A]/70 sm:line-clamp-1">{item.title}</span></Link></div>
  </article>;
  return <article data-feed-id={item.key} className="feed-theme-card w-full min-w-0 max-w-full overflow-hidden rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-5 text-[var(--color-text-1)]">
    <p className="text-[11px] font-bold uppercase tracking-[0.08em] text-[#F5B800]">Legislation - {item.billId.toUpperCase()}</p>
    <h2 className="mt-3 text-xl font-bold">{item.title}</h2>
    {item.latestAction && <p className="mt-3 leading-6 text-[#DDE2F4]">{item.latestAction}</p>}
    <Link className="mt-4 inline-flex min-h-11 items-center gap-2 rounded-lg bg-[#F5B800] px-4 text-sm font-bold text-[#080E1A]" to={`/politics/bill/${item.billId}`}><Zap className="h-4 w-4 fill-current" />Act on {item.billId.toUpperCase()}</Link>
  </article>;
}

export default function WatchVideoPage() {
  const { videoId } = useParams();
  const location = useLocation();
  const navigate = useNavigate();
  const navigationType = useNavigationType();
  const { authedFetch, isAuthenticated, loading: authLoading, user } = useAuth();
  const searchParams = new URLSearchParams(location.search);
  const selectedIssueSlug = searchParams.get('issue') || '';
  const parsedAuthorId = Number(searchParams.get('author'));
  const selectedAuthorId = Number.isInteger(parsedAuthorId) && parsedAuthorId > 0 ? parsedAuthorId : null;
  const requestedAuthorName = searchParams.get('name')?.trim().slice(0, 80) || '';
  const authorFilterActive = selectedAuthorId !== null;
  const requestedFeedType = searchParams.get('feed');
  const selectedSystemId = (searchParams.get('system') || '').trim().slice(0, 100);
  const systemFocusActive = Boolean(selectedSystemId);
  const selectedFeedType: GovernmentFeedType = requestedFeedType && GOVERNMENT_FEED_TYPES.includes(requestedFeedType as GovernmentFeedType)
    ? requestedFeedType as GovernmentFeedType
    : 'all';
  const canRestoreFeedPosition = !videoId && !searchParams.get('post') && !searchParams.get('compose') && !systemFocusActive;
  const restoreFeedPosition = canRestoreFeedPosition && shouldRestoreFeedScroll(
    navigationType,
    Number(window.history.state?.idx || 0),
    performanceNavigationType(),
    hasFeedSessionMarker(),
  );
  const seenStorageKey = `${SEEN_FEED_STORAGE_PREFIX}${user?.id || 'guest'}`;
  const feedScrollStorageKey = `${FEED_SCROLL_STORAGE_PREFIX}${user?.id || 'guest'}:${selectedIssueSlug}:${selectedFeedType}:${selectedAuthorId || 0}`;
  const [seenAtLoad, setSeenAtLoad] = useState<Set<string>>(() => readSeenFeedKeys(seenStorageKey));
  const [seenInView, setSeenInView] = useState<Set<string>>(() => new Set());
  const [seenReady, setSeenReady] = useState(false);
  const seenDuringVisit = useRef(new Set(seenAtLoad));
  const seenSyncQueue = useRef(new Set<string>());
  const seenSyncTimer = useRef<number | null>(null);
  const unseenDiscoveryAttempts = useRef(0);
  const restorationContextKey = `${feedScrollStorageKey}:${restoreFeedPosition ? 'restore' : 'fresh'}`;
  const restoreState = useRef<FeedScrollState | null>(readFeedScrollState(feedScrollStorageKey, restoreFeedPosition));
  const restoreStorageKey = useRef(restorationContextKey);
  const restoringScroll = useRef(Boolean(restoreState.current));
  const restorationLoadAttempts = useRef(0);
  if (restoreStorageKey.current !== restorationContextKey) {
    restoreStorageKey.current = restorationContextKey;
    restoreState.current = readFeedScrollState(feedScrollStorageKey, restoreFeedPosition);
    restoringScroll.current = Boolean(restoreState.current);
    restorationLoadAttempts.current = 0;
  }
  const initialVideoId = useRef(videoId || '');
  const initialIssueSlug = useRef(selectedIssueSlug);
  const initialVideoIds = useRef(new Set<string>());
  const initialPostIds = useRef(new Set<number>());
  const initialGovernmentIds = useRef(new Set<string>());
  const continuationBatchByKey = useRef(new Map<string, number>());
  const continuationBatchCounter = useRef(0);
  const governmentRankingToken = useRef<string | null>(null);
  const scrolledTarget = useRef('');
  const commentsTrigger = useRef<HTMLElement | null>(null);
  const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const reducedData = useReducedData();
  const [videos, setVideos] = useState<Video[]>([]);
  const [posts, setPosts] = useState<PublicDiscussionPost[]>([]);
  const [governmentEvents, setGovernmentEvents] = useState<GovernmentFeedEvent[]>([]);
  const [topics, setTopics] = useState<Topic[]>([]);
  const [fallbacks, setFallbacks] = useState<CivicFallback[]>([]);
  const [activeId, setActiveId] = useState('');
  const [loaded, setLoaded] = useState(false);
  const [feedTransitioning, setFeedTransitioning] = useState(false);
  const [error, setError] = useState('');
  const [continuationError, setContinuationError] = useState('');
  const [nextVideoCursor, setNextVideoCursor] = useState<string | null>(null);
  const [videoCatalogExhausted, setVideoCatalogExhausted] = useState(false);
  const [communityCatalogExhausted, setCommunityCatalogExhausted] = useState(false);
  const [communityCursor, setCommunityCursor] = useState<string | null>(null);
  const [communityOffset, setCommunityOffset] = useState(0);
  const [governmentOffset, setGovernmentOffset] = useState(0);
  const [governmentCatalogExhausted, setGovernmentCatalogExhausted] = useState(false);
  const [agendaLoaded, setAgendaLoaded] = useState(false);
  const [billOffset, setBillOffset] = useState(0);
  const [billCatalogExhausted, setBillCatalogExhausted] = useState(false);
  const [loadingContinuation, setLoadingContinuation] = useState(false);
  const [retryKey, setRetryKey] = useState(0);
  const [feedRevision, setFeedRevision] = useState(0);
  const [commentsVideoId, setCommentsVideoId] = useState(() => new URLSearchParams(location.search).get('comments') === '1' ? (videoId || '') : '');
  const [commentsPostId, setCommentsPostId] = useState<number | null>(null);
  const [commentsGovernmentId, setCommentsGovernmentId] = useState('');
  const [composerOpen, setComposerOpen] = useState(() => new URLSearchParams(location.search).get('compose') === '1');
  const [composerAction, setComposerAction] = useState<ComposerAction>('');
  const [feedPreferences, setFeedPreferences] = useState<FeedPreferences>(DEFAULT_FEED_PREFERENCES);
  const [preferencesLoaded, setPreferencesLoaded] = useState(false);
  const [preferencesOpen, setPreferencesOpen] = useState(false);
  const hiddenFeedTypes = useMemo(() => new Set(feedPreferences.hidden_types), [feedPreferences.hidden_types]);
  const communityEnabled = !systemFocusActive && (authorFilterActive || (selectedFeedType === 'all' && !hiddenFeedTypes.has('community')));
  const governmentEnabled = systemFocusActive || (!authorFilterActive && (selectedFeedType !== 'all' || !hiddenFeedTypes.has('system')));
  const legislationEnabled = !systemFocusActive && !authorFilterActive && !hiddenFeedTypes.has('system') && !hiddenFeedTypes.has('legislation');
  const followingOnly = !authorFilterActive && communityEnabled && isAuthenticated && feedPreferences.community_scope === 'following';
  const guestHiddenTypes = isAuthenticated ? undefined : feedPreferences.hidden_types;
  const continuationInFlight = useRef(false);
  const continuationGeneration = useRef(0);
  const feedRequestId = useRef(0);
  const hasRenderedFeed = useRef(false);
  const continuationSentinel = useRef<HTMLDivElement>(null);

  useEffect(() => {
    try { window.sessionStorage.setItem(FEED_SESSION_MARKER, '1'); } catch { /* Session marker is best effort. */ }
  }, []);

  const flushSeenSync = useCallback(async () => {
    if (!isAuthenticated || !seenSyncQueue.current.size) return;
    const keys = Array.from(seenSyncQueue.current).slice(0, 100);
    keys.forEach((key) => seenSyncQueue.current.delete(key));
    try {
      await recordSeenFeedKeys(authedFetch, keys);
    } catch {
      // Keep failed writes queued. The local cache still prevents repetition
      // in this browser and a later impression will retry the account sync.
      keys.forEach((key) => seenSyncQueue.current.add(key));
    }
  }, [authedFetch, isAuthenticated]);

  useEffect(() => {
    if (authLoading) return;
    let active = true;
    const controller = new AbortController();
    setSeenReady(false);
    unseenDiscoveryAttempts.current = 0;
    const local = readSeenFeedKeys(seenStorageKey);
    if (!isAuthenticated) {
      setSeenAtLoad(local);
      setSeenReady(true);
      return () => { active = false; controller.abort(); };
    }
    void fetchSeenFeedKeys(authedFetch, controller.signal)
      .then((serverKeys) => {
        if (!active) return;
        // The server returns newest first; the local cache retains the tail.
        const merged = new Set([...serverKeys.slice().reverse(), ...local]);
        persistSeenFeedKeys(seenStorageKey, merged);
        setSeenAtLoad(merged);
      })
      .catch(() => { if (active) setSeenAtLoad(local); })
      .finally(() => { if (active) setSeenReady(true); });
    return () => { active = false; controller.abort(); };
  }, [authLoading, authedFetch, isAuthenticated, seenStorageKey]);

  useEffect(() => { unseenDiscoveryAttempts.current = 0; }, [feedScrollStorageKey]);

  // Mobile Safari can retain a horizontal page offset when the topic menu
  // changes only the query string. Reset x independently so restoring a
  // topic's saved vertical position cannot reopen the feed off-screen.
  useLayoutEffect(() => {
    return settleFeedHorizontalScroll();
  }, [feedScrollStorageKey]);

  useEffect(() => () => {
    if (seenSyncTimer.current !== null) window.clearTimeout(seenSyncTimer.current);
    seenSyncTimer.current = null;
    void flushSeenSync();
  }, [flushSeenSync]);

  useEffect(() => {
    let active = true;
    setPreferencesLoaded(false);
    if (!isAuthenticated) {
      setFeedPreferences(readGuestFeedPreferences());
      setPreferencesLoaded(true);
      return () => { active = false; };
    }
    void fetchFeedPreferences(authedFetch)
      .then((preferences) => { if (active) setFeedPreferences(preferences); })
      .catch(() => { if (active) setFeedPreferences(DEFAULT_FEED_PREFERENCES); })
      .finally(() => { if (active) setPreferencesLoaded(true); });
    return () => { active = false; };
  }, [authedFetch, isAuthenticated]);

  useEffect(() => {
    if (new URLSearchParams(location.search).get('compose') === '1') {
      setComposerAction('');
      setComposerOpen(true);
    }
  }, [location.search]);

  const saveFeedPreferences = async (preferences: FeedPreferences) => {
    const saved = isAuthenticated
      ? await updateFeedPreferences(authedFetch, preferences)
      : writeGuestFeedPreferences(preferences);
    setFeedPreferences(saved);
    setFeedRevision((value) => value + 1);
  };

  const hideOfficialType = async (type: Exclude<GovernmentFeedType, 'all'>) => {
    const preferences = {
      ...feedPreferences,
      hidden_types: Array.from(new Set([...feedPreferences.hidden_types, type])),
    };
    await saveFeedPreferences(preferences);
  };

  const updateVideo = (next: Video) => setVideos((current) => current.map((item) => item.video_id === next.video_id ? next : item));
  const updatePost = (next: PublicDiscussionPost) => setPosts((current) => current.map((item) => item.id === next.id ? next : item));
  const updateGovernment = (next: GovernmentFeedEvent) => setGovernmentEvents((current) => current.map((item) => item.id === next.id ? next : item));
  const settleFeedAfterRemoval = () => {
    settleFeedHorizontalScroll();
  };
  const removeVideo = (removedId: string) => {
    setVideos((current) => current.filter((item) => item.video_id !== removedId));
    settleFeedAfterRemoval();
  };
  const removePost = (removedId: number) => {
    setPosts((current) => current.filter((item) => item.id !== removedId));
    settleFeedAfterRemoval();
  };
  const openComposer = (action: ComposerAction = '') => { setComposerAction(action); setComposerOpen(true); };
  const closeComposer = () => { setComposerOpen(false); setComposerAction(''); if (new URLSearchParams(location.search).get('compose') === '1') navigate('/', { replace: true }); };
  const openComments = (item: Video) => { commentsTrigger.current = document.activeElement instanceof HTMLElement ? document.activeElement : null; setCommentsVideoId(item.video_id); };
  const closeComments = () => { setCommentsVideoId(''); window.setTimeout(() => commentsTrigger.current?.focus(), 0); };
  const updateGovernmentReaction = async (item: GovernmentFeedEvent, reaction: 'like' | 'disagree', active: boolean) => {
    if (!isAuthenticated) { navigate(`/login?next=${encodeURIComponent(location.pathname + location.search)}`); return; }
    const engagement = await setGovernmentFeedReaction(authedFetch, item.id, reaction, active);
    updateGovernment({ ...item, ...engagement });
  };
  const updateGovernmentBookmark = async (item: GovernmentFeedEvent, active: boolean) => {
    if (!isAuthenticated) { navigate(`/login?next=${encodeURIComponent(location.pathname + location.search)}`); return; }
    const engagement = await setGovernmentFeedBookmark(authedFetch, item.id, active);
    updateGovernment({ ...item, ...engagement });
  };
  const insertPublishedItem = async (postId: number, kind: PublishedPostKind, proposalSlug?: string) => {
    let route = proposalSlug ? `/agenda/proposals/${encodeURIComponent(proposalSlug)}` : publishedFeedPath(postId, kind);
    try {
      // The discussion row is the write source of truth and is available as soon
      // as publishing succeeds. Put it into the feed immediately instead of
      // waiting for the separate video-feed projection or a cached list reload.
      const createdPost = await fetchPublicDiscussion(postId, true) as unknown as PublicDiscussionPost;
      initialPostIds.current.add(createdPost.id);
      setPosts((current) => [createdPost, ...current.filter((item) => item.id !== createdPost.id)]);
      route = proposalSlug ? route : publishedFeedPath(postId, 'post');
    } catch {
      // Keep the existing list refresh as a compatibility fallback if an older
      // backend cannot return the newly created discussion detail yet.
      setFeedRevision((value) => value + 1);
    }
    if (kind === 'video') {
      try {
        const createdId = `community-${postId}`;
        const response = await authedFetch(`${getApiBaseUrl()}/videos/${encodeURIComponent(createdId)}`);
        if (!response.ok) throw new Error('The new video could not be loaded.');
        const created = await response.json() as Video;
        initialVideoIds.current.add(created.video_id);
        setVideos((current) => [created, ...current.filter((item) => item.video_id !== created.video_id)]);
        route = proposalSlug ? route : publishedFeedPath(postId, 'video');
      } catch {
        // The discussion card is already visible. The background reconciliation
        // below will upgrade it to the richer video card when processing catches up.
      }
    }
    navigate(route, { replace: true });
    resetFeedScroll();
    // Background moderation, poster work, and summaries may finish after the
    // optimistic insert. Refresh only this card so the whole feed never flashes
    // back through its loading state ten seconds after a successful post.
    window.setTimeout(() => {
      void reconcilePublishedFeedItem({
        kind,
        loadPost: () => fetchPublicDiscussion(postId, true, true) as unknown as Promise<PublicDiscussionPost>,
        loadVideo: async () => {
          const response = await authedFetch(`${getApiBaseUrl()}/videos/${encodeURIComponent(`community-${postId}`)}`);
          if (!response.ok) throw new Error('The published video is not available yet.');
          return await response.json() as Video;
        },
        onPost: (next) => {
          initialPostIds.current.add(next.id);
          setPosts((current) => [next, ...current.filter((item) => item.id !== next.id)]);
        },
        onVideo: (next) => {
          initialVideoIds.current.add(next.video_id);
          setVideos((current) => [next, ...current.filter((item) => item.video_id !== next.video_id)]);
        },
      });
    }, 10000);
  };

  useEffect(() => {
    const controller = new AbortController();
    void authedFetch(`${getApiBaseUrl()}/issues`, { signal: controller.signal })
      .then((response) => response.ok ? response.json() : Promise.reject(new Error('Topics unavailable')))
      .then((payload: { items?: Topic[]; posting_topics?: Topic[] }) => {
        const topics = [...(payload.items || []), ...(payload.posting_topics || [])];
        setTopics(topics.filter((topic, index) => topics.findIndex((item) => item.slug === topic.slug) === index).map(({ slug, title }) => ({ slug, title })));
      })
      .catch((reason) => { if (reason?.name !== 'AbortError') setTopics([]); });
    return () => controller.abort();
  }, [authedFetch]);

  useEffect(() => {
    const controller = new AbortController();
    const requestId = ++feedRequestId.current;
    continuationGeneration.current += 1;
    continuationInFlight.current = false;
    setLoadingContinuation(false);
    const loadFeed = async () => {
      if (authLoading || !preferencesLoaded || !seenReady) return;
      if (!restoreState.current) resetFeedScroll();
      setSeenAtLoad(readSeenFeedKeys(seenStorageKey));
      if (!hasRenderedFeed.current) setLoaded(false);
      else setFeedTransitioning(true);
      setError('');
      governmentRankingToken.current = null;
      const issueFilter = selectedIssueSlug ? `&issue_slug=${encodeURIComponent(selectedIssueSlug)}` : '';
      const authorFilter = selectedAuthorId ? `&author_id=${selectedAuthorId}` : '';
      const governmentRequest = systemFocusActive
        ? fetchGovernmentFeedEvent(authedFetch, selectedSystemId, controller.signal).then((item) => ({ items: [item], next_offset: null, has_more: false, ranking_token: null }))
        : governmentEnabled
          ? fetchGovernmentFeed(authedFetch, { limit: GOVERNMENT_PAGE_SIZE, issueSlug: selectedIssueSlug || undefined, feedType: selectedFeedType, hiddenTypes: guestHiddenTypes, signal: controller.signal }).catch(() => ({ items: [] as GovernmentFeedEvent[], next_offset: null, has_more: false, ranking_token: null }))
          : Promise.resolve({ items: [] as GovernmentFeedEvent[], next_offset: null, has_more: false, ranking_token: null });
      const [feedResponse, community, government] = await Promise.all([
        communityEnabled ? authedFetch(`${getApiBaseUrl()}/videos?limit=${VIDEO_PAGE_SIZE}${issueFilter}${authorFilter}${followingOnly ? '&following=true' : ''}`, { signal: controller.signal }) : Promise.resolve(new Response(JSON.stringify({ videos: [], next_cursor: null, has_more: false }), { status: 200 })),
        communityEnabled ? fetchPublicDiscussions(selectedIssueSlug || undefined, undefined, 0, COMMUNITY_PAGE_SIZE, authorFilterActive ? 'all' : 'discussions', controller.signal, followingOnly, selectedAuthorId || undefined).catch(() => ({ total: 0, total_is_estimate: false, limit: COMMUNITY_PAGE_SIZE, offset: 0, next_cursor: null, has_more: false, items: [] as PublicDiscussionPost[] })) : Promise.resolve({ total: 0, total_is_estimate: false, limit: COMMUNITY_PAGE_SIZE, offset: 0, next_cursor: null, has_more: false, items: [] as PublicDiscussionPost[] }),
        governmentRequest,

      ]);
      if (!feedResponse.ok) throw new Error('Feed could not load');
      const feed = await feedResponse.json() as Feed;
      let items = feed.videos;
      const requestedId = selectedIssueSlug === initialIssueSlug.current ? initialVideoId.current : '';
      if (requestedId && !items.some((item) => item.video_id === requestedId)) {
        const exactResponse = await authedFetch(`${getApiBaseUrl()}/videos/${encodeURIComponent(requestedId)}`, { signal: controller.signal });
        if (!exactResponse.ok) throw new Error(exactResponse.status === 404 ? 'This civic video is unavailable.' : 'Feed could not load');
        items = [await exactResponse.json() as Video, ...items];
      }
      const communityItems = Array.isArray(community?.items) ? community.items : [];
      const governmentItems = Array.isArray(government?.items) ? government.items : [];
      if (controller.signal.aborted || requestId !== feedRequestId.current) return;
      initialVideoIds.current = new Set(items.map((item) => item.video_id));
      initialPostIds.current = new Set(communityItems.map((item) => item.id));
      initialGovernmentIds.current = new Set(governmentItems.map((item) => item.id));
      continuationBatchByKey.current.clear();
      continuationBatchCounter.current = 0;
      setFallbacks([]); setAgendaLoaded(false); setBillOffset(0); setBillCatalogExhausted(false); setCommunityCatalogExhausted(false); setCommunityCursor(null); setCommunityOffset(0); setGovernmentCatalogExhausted(false); setGovernmentOffset(0);
      setVideos(appendUniqueVideoItems([], items)); setPosts(communityItems); setGovernmentEvents(governmentItems);
      setCommunityCursor(community.next_cursor);
      setCommunityOffset(communityItems.length);
      setCommunityCatalogExhausted(!communityEnabled || !community.has_more);
      setGovernmentOffset(government.next_offset ?? governmentItems.length);
      governmentRankingToken.current = government.ranking_token;
      setGovernmentCatalogExhausted(!governmentEnabled || !government.has_more);
      setNextVideoCursor(feed.next_cursor); setVideoCatalogExhausted(!communityEnabled || !feed.has_more || !feed.next_cursor);
      hasRenderedFeed.current = true;
      setLoaded(true);
      setFeedTransitioning(false);
    };
    void loadFeed().catch((reason) => {
      if (reason.name !== 'AbortError' && requestId === feedRequestId.current) {
        setError(reason.message); setLoaded(true); setFeedTransitioning(false);
      }
    });
    return () => controller.abort();
  }, [authLoading, authorFilterActive, authedFetch, canRestoreFeedPosition, communityEnabled, feedRevision, feedScrollStorageKey, followingOnly, governmentEnabled, guestHiddenTypes, preferencesLoaded, restoreFeedPosition, retryKey, seenReady, seenStorageKey, selectedAuthorId, selectedFeedType, selectedIssueSlug, selectedSystemId, systemFocusActive]);

  const appendUniqueVideos = useCallback((incoming: Video[], batch: number) => setVideos((current) => {
    const seen = new Set(current.map((item) => item.video_id));
    incoming.forEach((item) => {
      if (!seen.has(item.video_id)) continuationBatchByKey.current.set(`video:${item.video_id}`, batch);
    });
    return appendUniqueVideoItems(current, incoming);
  }), []);
  const appendUniquePosts = useCallback((incoming: PublicDiscussionPost[], batch: number) => setPosts((current) => {
    const seen = new Set(current.map((item) => item.id));
    incoming.forEach((item) => {
      if (!seen.has(item.id)) continuationBatchByKey.current.set(`post:${item.id}`, batch);
    });
    return [...current, ...incoming.filter((item) => !seen.has(item.id))];
  }), []);
  const appendUniqueGovernmentEvents = useCallback((incoming: GovernmentFeedEvent[], batch: number) => setGovernmentEvents((current) => {
    const seen = new Set(current.map((item) => item.id));
    incoming.forEach((item) => {
      if (!seen.has(item.id)) continuationBatchByKey.current.set(`government:${item.id}`, batch);
    });
    return [...current, ...incoming.filter((item) => !seen.has(item.id))];
  }), []);
  const appendUniqueFallbacks = useCallback((incoming: CivicFallback[]) => setFallbacks((current) => { const seen = new Set(current.map((item) => item.key)); return [...current, ...incoming.filter((item) => !seen.has(item.key))]; }), []);
  const loadContinuation = useCallback(async ({ silent = false }: { silent?: boolean } = {}) => {
    if (continuationInFlight.current) return;
    const generation = continuationGeneration.current;
    continuationInFlight.current = true;
    if (!silent) setLoadingContinuation(true);
    setContinuationError('');
    const continuationBatch = ++continuationBatchCounter.current;
    try {
      const realContentRequests: Array<Promise<void>> = [];
      if (communityEnabled && !videoCatalogExhausted && nextVideoCursor) {
        realContentRequests.push((async () => {
          const issueFilter = selectedIssueSlug ? `&issue_slug=${encodeURIComponent(selectedIssueSlug)}` : '';
          const authorFilter = selectedAuthorId ? `&author_id=${selectedAuthorId}` : '';
          const response = await fetchFeedContinuation<Response>((signal) => authedFetch(`${getApiBaseUrl()}/videos?limit=${VIDEO_PAGE_SIZE}&cursor=${encodeURIComponent(nextVideoCursor)}${issueFilter}${authorFilter}${followingOnly ? '&following=true' : ''}`, { signal }));
          if (!response.ok) throw new Error('More civic videos are temporarily unavailable.');
          const page = await response.json() as Feed;
          if (generation !== continuationGeneration.current) return;
          appendUniqueVideos(page.videos, continuationBatch);
          const stalledCursor = page.has_more && (!page.next_cursor || page.next_cursor === nextVideoCursor);
          setNextVideoCursor(stalledCursor ? null : page.next_cursor);
          setVideoCatalogExhausted(!page.has_more || stalledCursor);
        })());
      }
      if (communityEnabled && !communityCatalogExhausted) {
        realContentRequests.push((async () => {
          const page = await fetchFeedContinuation((signal) => fetchPublicDiscussions(selectedIssueSlug || undefined, undefined, communityCursor ? 0 : communityOffset, COMMUNITY_PAGE_SIZE, authorFilterActive ? 'all' : 'discussions', signal, followingOnly, selectedAuthorId || undefined, communityCursor));
          if (generation !== continuationGeneration.current) return;
          const items = Array.isArray(page.items) ? page.items : [];
          appendUniquePosts(items, continuationBatch);
          const stalledCursor = Boolean(communityCursor && page.has_more && page.next_cursor === communityCursor);
          setCommunityCursor(stalledCursor ? null : page.next_cursor);
          setCommunityOffset((current) => current + items.length);
          setCommunityCatalogExhausted(items.length === 0 || !page.has_more || stalledCursor);
        })());
      }
      if (governmentEnabled && !governmentCatalogExhausted) {
        realContentRequests.push((async () => {
          const page = await fetchFeedContinuation((signal) => fetchGovernmentFeed(authedFetch, {
            limit: GOVERNMENT_PAGE_SIZE,
            offset: governmentOffset,
            issueSlug: selectedIssueSlug || undefined,
            feedType: selectedFeedType,
            hiddenTypes: guestHiddenTypes,
            rankingToken: governmentRankingToken.current,
            signal,
          }));
          if (generation !== continuationGeneration.current) return;
          if (page.ranking_token) governmentRankingToken.current = page.ranking_token;
          appendUniqueGovernmentEvents(page.items, continuationBatch);
          const nextOffset = page.next_offset ?? governmentOffset + page.items.length;
          setGovernmentOffset(nextOffset);
          setGovernmentCatalogExhausted(!page.has_more || page.items.length === 0);
        })());
      }
      if (realContentRequests.length) {
        const results = await Promise.allSettled(realContentRequests);
        if (generation !== continuationGeneration.current) return;
        const failed = results.find((result): result is PromiseRejectedResult => result.status === 'rejected');
        if (failed) throw failed.reason;
        return;
      }
      if (selectedFeedType !== 'all' || !legislationEnabled) return;
      if (!agendaLoaded) {
        const response = await authedFetch(`${getApiBaseUrl()}/issues`);
        if (!response.ok) throw new Error('Civic issue context is temporarily unavailable.');
        const agenda = await response.json() as { items?: Array<{ slug: string; title: string; summary?: string | null; evidence_note?: string | null; bill_count?: number }> };
        if (generation !== continuationGeneration.current) return;
        appendUniqueFallbacks((agenda.items || []).map((item) => ({ kind: 'agenda', key: `agenda:${item.slug}`, slug: item.slug, title: item.title, summary: item.summary || null, evidenceNote: item.evidence_note || null, billCount: item.bill_count || 0 })));
        setAgendaLoaded(true); return;
      }
      if (billCatalogExhausted) return;
      const response = await authedFetch(`${getApiBaseUrl()}/politics/bills?limit=${CIVIC_PAGE_SIZE}&offset=${billOffset}`);
      if (!response.ok) throw new Error('Legislation is temporarily unavailable.');
      const page = await response.json() as { total: number; bills?: Array<{ bill_id: string; title?: string | null; latest_action_text?: string | null; latest_action_date?: string | null }> };
      if (generation !== continuationGeneration.current) return;
      const bills = page.bills || [];
      appendUniqueFallbacks(bills.map((bill) => ({ kind: 'bill', key: `bill:${bill.bill_id}`, billId: bill.bill_id, title: bill.title || bill.bill_id.toUpperCase(), latestAction: bill.latest_action_text || null, latestActionDate: bill.latest_action_date || null })));
      const nextOffset = billOffset + bills.length; setBillOffset(nextOffset); setBillCatalogExhausted(bills.length === 0 || nextOffset >= page.total);
    } catch (reason) {
      if (generation === continuationGeneration.current) setContinuationError(reason instanceof Error ? reason.message : 'More civic material is temporarily unavailable.');
    }
    finally {
      if (generation === continuationGeneration.current) {
        continuationInFlight.current = false;
        if (!silent) setLoadingContinuation(false);
      }
    }
  }, [agendaLoaded, appendUniqueFallbacks, appendUniqueGovernmentEvents, appendUniquePosts, appendUniqueVideos, authorFilterActive, authedFetch, billCatalogExhausted, billOffset, communityCatalogExhausted, communityCursor, communityEnabled, communityOffset, followingOnly, governmentCatalogExhausted, governmentEnabled, governmentOffset, guestHiddenTypes, legislationEnabled, nextVideoCursor, selectedAuthorId, selectedFeedType, selectedIssueSlug, videoCatalogExhausted]);

  useEffect(() => { if (loaded && !error && !videos.length && !posts.length && !governmentEvents.length && !billCatalogExhausted) void loadContinuation({ silent: true }); }, [billCatalogExhausted, error, governmentEvents.length, loadContinuation, loaded, posts.length, videos.length]);
  useEffect(() => {
    const pendingIds = videos.filter((item) => item.content_origin === 'community' && (item.summary_status === 'pending' || item.summary_status === 'processing')).map((item) => item.video_id);
    if (!pendingIds.length) return;
    let stopped = false;
    const refresh = async () => {
      const results = await Promise.all(pendingIds.map(async (id) => {
        try {
          const response = await authedFetch(`${getApiBaseUrl()}/videos/${encodeURIComponent(id)}`);
          return response.ok ? await response.json() as Video : null;
        } catch { return null; }
      }));
      if (stopped) return;
      setVideos((current) => current.map((item) => results.find((next) => next?.video_id === item.video_id) || item));
    };
    const timer = window.setInterval(() => void refresh(), 3000);
    return () => { stopped = true; window.clearInterval(timer); };
  }, [authedFetch, videos]);
  useEffect(() => {
    const sentinel = continuationSentinel.current;
    const exhausted = authorFilterActive
      ? videoCatalogExhausted && communityCatalogExhausted
      : selectedFeedType === 'all'
        ? videoCatalogExhausted && communityCatalogExhausted && governmentCatalogExhausted && agendaLoaded && billCatalogExhausted
        : governmentCatalogExhausted;
    if (!sentinel || !loaded || error || exhausted) return;
    if (typeof IntersectionObserver === 'undefined') {
      const nearEnd = () => {
        if (document.documentElement.scrollHeight - window.scrollY - window.innerHeight < window.innerHeight * 2) void loadContinuation();
      };
      window.addEventListener('scroll', nearEnd, { passive: true });
      return () => window.removeEventListener('scroll', nearEnd);
    }
    const observer = new IntersectionObserver((entries) => {
      if (entries.some((entry) => entry.isIntersecting)) void loadContinuation();
    }, { rootMargin: '800px 0px' });
    observer.observe(sentinel);
    return () => observer.disconnect();
  }, [agendaLoaded, authorFilterActive, billCatalogExhausted, communityCatalogExhausted, error, governmentCatalogExhausted, loadContinuation, loaded, selectedFeedType, videoCatalogExhausted]);
  useEffect(() => {
    if (!loaded || !videoId || !videos.length) return;
    const routeId = `video:${videoId}`;
    if (scrolledTarget.current === routeId) return;
    const requested = Array.from(document.querySelectorAll<HTMLElement>('[data-video-id]')).find((node) => node.dataset.videoId === videoId);
    if (!requested) return;
    scrolledTarget.current = routeId;
    const firstFeedEntry = document.querySelector<HTMLElement>('[data-feed-post-id], [data-video-id], [data-official-event-id]');
    if (requested && requested === firstFeedEntry) {
      resetFeedScroll();
      return;
    }
    requested?.scrollIntoView?.({ block: 'start' });
  }, [loaded, videoId, videos]);
  useEffect(() => {
    if (!loaded || !videoId || videos.some((item) => item.video_id === videoId)) return;
    const controller = new AbortController();
    void (async () => {
      const response = await authedFetch(`${getApiBaseUrl()}/videos/${encodeURIComponent(videoId)}`, { signal: controller.signal });
      if (!response.ok) {
        const communityPostId = /^community-([1-9][0-9]*)$/.exec(videoId)?.[1];
        if (response.status === 404 && communityPostId) {
          const postResponse = await authedFetch(`${getApiBaseUrl()}/discussions/${communityPostId}`, { signal: controller.signal });
          if (postResponse.ok) {
            navigate(`/?post=${communityPostId}`, { replace: true });
            return;
          }
        }
        throw new Error('Video unavailable');
      }
      const item = await response.json() as Video;
        setVideos((current) => appendUniqueVideoItems([], [item, ...current]));
    })().catch((reason) => { if (reason?.name !== 'AbortError') setContinuationError('This civic video is temporarily unavailable.'); });
    return () => controller.abort();
  }, [authedFetch, loaded, navigate, videoId, videos]);
  useEffect(() => {
    if (!loaded || !posts.length) return;
    const postId = Number(new URLSearchParams(location.search).get('post'));
    if (!Number.isInteger(postId) || postId <= 0) return;
    const routeId = `post:${postId}`;
    if (scrolledTarget.current === routeId) return;
    const requested = document.querySelector<HTMLElement>(`[data-feed-post-id="${postId}"]`);
    if (!requested) return;
    scrolledTarget.current = routeId;
    const firstFeedEntry = document.querySelector<HTMLElement>('[data-feed-post-id], [data-video-id], [data-official-event-id]');
    if (requested && requested === firstFeedEntry) {
      resetFeedScroll();
      return;
    }
    requested?.scrollIntoView?.({ block: 'start' });
  }, [loaded, location.search, posts]);

  const mixedItems = useMemo(() => {
    const videoPostIds = new Set(videos.flatMap((item) => {
      const match = /^community-([1-9][0-9]*)$/.exec(item.video_id);
      return match ? [Number(match[1])] : [];
    }));
    const initialOrganic: OrganicFeedEntry[] = [
      ...posts
        .filter((item) => initialPostIds.current.has(item.id) && !videoPostIds.has(item.id))
        .map((item) => ({ kind: 'post' as const, time: new Date(item.created_at).getTime() || 0, item })),
      ...videos
        .filter((item) => initialVideoIds.current.has(item.video_id))
        .map((item) => ({ kind: 'video' as const, time: new Date(item.published_at).getTime() || 0, item })),
    ].sort((a, b) => b.time - a.time);
    const initialOfficial: OfficialFeedEntry[] = governmentEvents
      .filter((item) => initialGovernmentIds.current.has(item.id))
      .map((item) => ({ kind: 'government' as const, time: new Date(item.published_at || item.occurred_at).getTime() || 0, item }))
      .sort((a, b) => b.time - a.time);

    const appendedOrganic = [
      ...posts
        .filter((item) => !initialPostIds.current.has(item.id) && !videoPostIds.has(item.id))
        .map((item) => ({ batch: continuationBatchByKey.current.get(`post:${item.id}`) ?? Number.MAX_SAFE_INTEGER, entry: { kind: 'post' as const, time: new Date(item.created_at).getTime() || 0, item } as OrganicFeedEntry })),
      ...videos
        .filter((item) => !initialVideoIds.current.has(item.video_id))
        .map((item) => ({ batch: continuationBatchByKey.current.get(`video:${item.video_id}`) ?? Number.MAX_SAFE_INTEGER, entry: { kind: 'video' as const, time: new Date(item.published_at).getTime() || 0, item } as OrganicFeedEntry })),
    ];
    const appendedOfficial = governmentEvents
      .filter((item) => !initialGovernmentIds.current.has(item.id))
      .map((item) => ({ batch: continuationBatchByKey.current.get(`government:${item.id}`) ?? Number.MAX_SAFE_INTEGER, entry: { kind: 'government' as const, time: new Date(item.published_at || item.occurred_at).getTime() || 0, item } as OfficialFeedEntry }));
    const batchNumbers = Array.from(new Set([...appendedOrganic, ...appendedOfficial].map((item) => item.batch))).sort((a, b) => a - b);
    const appendedItems = batchNumbers.flatMap((batch) => interleaveOfficialUpdates(
      appendedOrganic.filter((item) => item.batch === batch).map((item) => item.entry).sort((a, b) => b.time - a.time),
      appendedOfficial.filter((item) => item.batch === batch).map((item) => item.entry).sort((a, b) => b.time - a.time),
    ));
    // Preserve first-page and continuation order within each group. A new
    // continuation must still appear above previously viewed records.
    // The feed scroll anchor keeps the reader's current card in place.
    const initialItems = interleaveOfficialUpdates(initialOrganic, initialOfficial) as MixedFeedEntry[];
    return prioritizeUnseenEntries([...initialItems, ...appendedItems] as MixedFeedEntry[], seenAtLoad, feedEntryKey);
  }, [governmentEvents, posts, seenAtLoad, videos]);
  const unseenCount = mixedItems.reduce((count, entry) => count + (seenAtLoad.has(feedEntryKey(entry)) ? 0 : 1), 0);
  const hasPreviouslySeen = mixedItems.some((entry) => seenAtLoad.has(feedEntryKey(entry)));
  const visibleMixedItems = mixedItems;
  const visibleItemKeys = JSON.stringify(visibleMixedItems.map(feedEntryKey));
  useEffect(() => {
    const cards = Array.from(document.querySelectorAll<HTMLElement>(
      '[data-feed-scroll-root] :is([data-feed-post-id], [data-video-id], [data-official-event-id])',
    ));
    let frame: number | null = null;
    const syncActiveVideo = () => {
      frame = null;
      const height = window.innerHeight;
      const anchor = Math.min(height * 0.35, 320);
      const visibleCards = cards
        .map((node) => ({ node, rect: node.getBoundingClientRect() }))
        .filter(({ rect }) => rect.bottom > 0 && rect.top < height);
      const selected = visibleCards.find(({ rect }) => rect.top <= anchor && rect.bottom > anchor)
        || visibleCards.sort((a, b) => Math.abs(a.rect.top - anchor) - Math.abs(b.rect.top - anchor))[0];
      const card = selected?.node;
      const media = card?.querySelector<HTMLElement>('[data-feed-autoplay-media]');
      const rect = media?.getBoundingClientRect();
      if (!card || !rect || document.hidden || rect.height <= 0
        || Math.min(rect.bottom, height) - Math.max(rect.top, 0) < Math.min(rect.height, height) / 2
        || rect.right <= 0 || rect.left >= window.innerWidth) {
        setActiveId('');
        return;
      }

      setActiveId(card.dataset.videoId || (card.dataset.feedPostId ? `post:${card.dataset.feedPostId}` : ''));
    };
    const scheduleSync = () => {
      if (frame === null) frame = window.requestAnimationFrame(syncActiveVideo);
    };
    const observer = typeof IntersectionObserver === 'undefined'
      ? undefined
      : new IntersectionObserver(scheduleSync, { threshold: [0, 0.25, 0.5, 0.75, 1] });
    for (const card of cards) {
      const media = card.querySelector('[data-feed-autoplay-media]');
      if (media) observer?.observe(media);
      observer?.observe(card);
    }
    scheduleSync();
    window.addEventListener('scroll', scheduleSync, { passive: true });
    window.addEventListener('resize', scheduleSync);
    document.addEventListener('visibilitychange', scheduleSync);
    return () => {
      observer?.disconnect();
      window.removeEventListener('scroll', scheduleSync);
      window.removeEventListener('resize', scheduleSync);
      document.removeEventListener('visibilitychange', scheduleSync);
      if (frame !== null) window.cancelAnimationFrame(frame);
    };
  }, [visibleItemKeys, videos, posts]);
  const firstPreviouslySeenIndex = systemFocusActive ? -1 : mixedItems.findIndex((entry) => seenAtLoad.has(feedEntryKey(entry)));
  const authorLabel = requestedAuthorName || videos[0]?.creator_label || posts[0]?.author.display_name || 'this user';
  const hasMoreFeed = systemFocusActive
    ? false
    : authorFilterActive
    ? !videoCatalogExhausted || !communityCatalogExhausted
    : selectedFeedType === 'all'
      ? !videoCatalogExhausted || !communityCatalogExhausted || !governmentCatalogExhausted || !agendaLoaded || !billCatalogExhausted
      : !governmentCatalogExhausted;

  useEffect(() => {
    // The first API page is usually the same newest page a returning member
    // saw last time. Search bounded continuation pages in the background so
    // unseen content, when available, becomes the first thing on screen.
    if (!loaded || !seenReady || seenAtLoad.size === 0 || restoreState.current || restoringScroll.current) return;
    if (unseenCount >= 6 || !hasMoreFeed || continuationInFlight.current) return;
    if (unseenDiscoveryAttempts.current >= 8) return;
    unseenDiscoveryAttempts.current += 1;
    void loadContinuation({ silent: true });
  }, [hasMoreFeed, loadContinuation, loaded, seenAtLoad, seenReady, unseenCount]);

  useEffect(() => {
    seenDuringVisit.current = new Set(seenAtLoad);
    setSeenInView(new Set());
  }, [seenAtLoad]);

  useEffect(() => {
    if (!canRestoreFeedPosition) return;
    const previous = window.history.scrollRestoration;
    window.history.scrollRestoration = 'manual';
    return () => { window.history.scrollRestoration = previous; };
  }, [canRestoreFeedPosition]);

  useEffect(() => {
    if (!loaded || !canRestoreFeedPosition) return;
    let frame = 0;
    const save = () => {
      frame = 0;
      if (!restoringScroll.current) saveFeedScrollState(feedScrollStorageKey);
    };
    const scheduleSave = () => {
      if (!frame) frame = window.requestAnimationFrame(save);
    };
    window.addEventListener('scroll', scheduleSave, { passive: true });
    return () => {
      window.removeEventListener('scroll', scheduleSave);
      if (frame) window.cancelAnimationFrame(frame);
      if (!restoringScroll.current) saveFeedScrollState(feedScrollStorageKey);
    };
  }, [canRestoreFeedPosition, feedScrollStorageKey, loaded]);

  useEffect(() => {
    const saved = restoreState.current;
    if (!loaded || !canRestoreFeedPosition || !saved) return;
    const cards = Array.from(document.querySelectorAll<HTMLElement>('[data-feed-post-id], [data-video-id], [data-official-event-id]'));
    const anchor = saved.anchorKey ? cards.find((node) => feedNodeKey(node) === saved.anchorKey) : null;
    if (anchor) {
      const top = Math.max(0, window.scrollY + anchor.getBoundingClientRect().top - saved.anchorOffset);
      window.scrollTo(0, top);
      restoreState.current = null;
      restoringScroll.current = false;
      return;
    }
    const enoughPage = document.documentElement.scrollHeight >= saved.y + window.innerHeight;
    if (!hasMoreFeed || enoughPage || restorationLoadAttempts.current >= 20) {
      window.scrollTo(0, saved.y);
      restoreState.current = null;
      restoringScroll.current = false;
      return;
    }
    if (!loadingContinuation) {
      restorationLoadAttempts.current += 1;
      void loadContinuation();
    }
  }, [canRestoreFeedPosition, fallbacks.length, hasMoreFeed, loadContinuation, loaded, loadingContinuation, mixedItems.length]);

  useEffect(() => {
    if (!loaded || !mixedItems.length || typeof IntersectionObserver === 'undefined') return;
    const timers = new Map<Element, number>();
    const commitSeen = (node: HTMLElement) => {
      const card = node.closest<HTMLElement>('[data-feed-post-id], [data-video-id], [data-official-event-id]');
      const key = card ? feedNodeKey(card) : '';
      if (!key || seenDuringVisit.current.has(key)) return;
      seenDuringVisit.current.add(key);
      setSeenInView((current) => new Set([...current, key]));
      persistSeenFeedKeys(seenStorageKey, seenDuringVisit.current);
      if (isAuthenticated) {
        seenSyncQueue.current.add(key);
        if (seenSyncTimer.current === null) {
          seenSyncTimer.current = window.setTimeout(() => {
            seenSyncTimer.current = null;
            void flushSeenSync();
          }, 500);
        }
      }
    };
    const observer = new IntersectionObserver((entries) => {
      entries.forEach((entry) => {
        const existing = timers.get(entry.target);
        const substantiallyVisible = entry.isIntersecting && (entry.intersectionRatio >= 0.5 || (entry.intersectionRect?.height || 0) >= Math.min(420, window.innerHeight * 0.6));
        if (substantiallyVisible) {
          if (!existing) {
            const timer = window.setTimeout(() => {
              timers.delete(entry.target);
              commitSeen(entry.target as HTMLElement);
            }, SEEN_VISIBILITY_DELAY_MS);
            timers.set(entry.target, timer);
          }
        } else if (existing) {
          window.clearTimeout(existing);
          timers.delete(entry.target);
        }
      });
    }, { threshold: Array.from({ length: 101 }, (_, index) => index / 100) });
    document.querySelectorAll<HTMLElement>('[data-feed-post-id], [data-video-id], [data-official-event-id]').forEach((node) => {
      // A long official record can exceed several mobile viewports. Reading
      // its headline is sufficient to count the record as seen.
      observer.observe(node.dataset.officialEventId ? node.querySelector('h2') || node : node);
    });
    return () => {
      observer.disconnect();
      timers.forEach((timer) => window.clearTimeout(timer));
    };
  }, [flushSeenSync, isAuthenticated, loaded, visibleItemKeys, seenStorageKey]);

  if (error) return <FeedPageFrame><section className="flex min-h-[70vh] flex-col items-center justify-center p-8 text-center" role="alert"><h1 className="text-3xl font-bold">Feed is temporarily unavailable</h1><p className="mt-3 max-w-lg leading-7 text-[#94A3B8]">The civic feed could not connect. Try again, or continue to the agenda.</p><div className="mt-6 flex gap-3"><button type="button" onClick={() => setRetryKey((value) => value + 1)} className="min-h-11 rounded-lg bg-[#F5B800] px-6 font-bold text-[#080E1A]">Try again</button><Link to="/agenda" className="flex min-h-11 items-center rounded-lg border border-[#475569] px-6 font-bold">Open the agenda</Link></div></section></FeedPageFrame>;
  if (!loaded) return <FeedPageFrame><section className="flex min-h-[70vh] items-center justify-center px-6 text-center">
    <FeedLoadingIndicator ariaLabel="Loading feed" />
  </section></FeedPageFrame>;

  const commentsVideo = videos.find((item) => item.video_id === commentsVideoId) || null;
  const commentsPost = posts.find((item) => item.id === commentsPostId) || null;
  const commentsGovernment = governmentEvents.find((item) => item.id === commentsGovernmentId) || null;
  return <>
    <FeedPageFrame>
        {systemFocusActive ? <section className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-4 sm:p-5" aria-label="Selected official update">
          <div><p className="text-xs font-bold uppercase tracking-[0.14em] text-[#F5B800]">Shared official update</p><h1 className="mt-1 text-xl font-bold">Source-linked public record</h1><p className="mt-1 text-sm text-[#94A3B8]">This permanent link opens the exact update that was shared.</p></div>
          <Link to="/" className="inline-flex min-h-11 items-center gap-2 rounded-lg border border-[#F5B800] px-4 text-sm font-bold text-[#F5B800] hover:bg-[#F5B800] hover:text-[#080E1A]">Open the full feed</Link>
        </section> : authorFilterActive ? <section className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-4 sm:p-5" aria-label="Selected member feed">
          <div><p className="text-xs font-bold uppercase tracking-[0.14em] text-[#F5B800]">Posts &amp; videos by</p><h1 className="mt-1 text-xl font-bold">{authorLabel}</h1><p className="mt-1 text-sm text-[#94A3B8]">Only this member's posts are shown.</p></div>
          <Link to="/" className="inline-flex min-h-11 items-center gap-2 rounded-lg border border-[#F5B800] px-4 text-sm font-bold text-[#F5B800] hover:bg-[#F5B800] hover:text-[#080E1A]">Back to main feed</Link>
        </section> : <>
          <div data-feed-tune-control className="flex justify-center pt-5 sm:pt-6">
            <button type="button" onClick={() => setPreferencesOpen(true)} className="inline-flex min-h-11 items-center gap-2 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] px-4 text-sm font-bold text-[var(--color-text-1)] hover:border-[#F5B800] hover:text-[#A17F00]"><SlidersHorizontal className="h-4 w-4" />Tune my feed</button>
          </div>
          <div className="-mx-1 px-1 pb-2 pt-0"><QuickComposer onOpen={openComposer} /></div>
        </>}
        {feedTransitioning && <div className="flex items-center gap-3 py-1 text-xs font-semibold text-[var(--color-text-2)]" role="status" aria-label="Updating feed topic"><span className="h-px flex-1 bg-[var(--color-border)]" /><span>Updating topic…</span><span className="h-px flex-1 bg-[var(--color-border)]" /></div>}
        {visibleMixedItems.map((entry, index) => <Fragment key={feedEntryKey(entry)}>
          {index === firstPreviouslySeenIndex && <div className="flex items-center gap-3 py-1 text-xs font-semibold text-[var(--color-text-2)]" role="status" aria-label="Caught up on new posts"><span className="h-px flex-1 bg-[var(--color-border)]" /><span>You’re caught up · Earlier posts below</span><span className="h-px flex-1 bg-[var(--color-border)]" /></div>}
          {!systemFocusActive && !seenAtLoad.has(feedEntryKey(entry)) && <div data-feed-new-marker className={`mb-2 flex items-center gap-2 px-1 text-[11px] font-bold uppercase tracking-[0.14em] text-[#F5B800] ${seenInView.has(feedEntryKey(entry)) ? 'invisible' : ''}`} aria-hidden={seenInView.has(feedEntryKey(entry)) || undefined} aria-label="New to you">
            <span aria-hidden="true" className="h-1.5 w-1.5 rounded-full bg-[#F5B800]" />New to you
          </div>}
          {entry.kind === 'government'
              ? <OfficialFeedCard item={entry.item} topics={topics} onReaction={(reaction, active) => updateGovernmentReaction(entry.item, reaction, active)} onSave={(active) => updateGovernmentBookmark(entry.item, active)} onComments={() => setCommentsGovernmentId(entry.item.id)} onHideType={(type) => void hideOfficialType(type)} onAddAgenda={() => openComposer('agenda')} />
              : entry.kind === 'post'
                ? <CommunityFeedPost item={entry.item} topics={topics} activeNativeVideo={activeId === `post:${entry.item.id}`} reducedMotion={reducedMotion} reducedData={reducedData} onNativeVideoActive={() => setActiveId(`post:${entry.item.id}`)} onChange={updatePost} onDeleted={() => removePost(entry.item.id)} onComments={() => setCommentsPostId(entry.item.id)} onAddAgenda={() => openComposer('agenda')} />
                : <VideoCard item={entry.item} topics={topics} active={activeId === entry.item.video_id} reducedMotion={reducedMotion} reducedData={reducedData} onActive={() => setActiveId(entry.item.video_id)} onChange={updateVideo} onDeleted={() => removeVideo(entry.item.video_id)} onComments={() => openComments(entry.item)} onAddAgenda={() => openComposer('agenda')} />}
        </Fragment>)}
        {fallbacks.map((item) => <CivicFallbackCard key={item.key} item={item} />)}
        {!mixedItems.length && !fallbacks.length && <section className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-8 text-center"><SquarePen className="mx-auto h-8 w-8 text-[#F5B800]" /><h1 className="mt-4 text-xl font-bold">{authorFilterActive ? `No posts from ${authorLabel} yet` : 'Start the civic conversation'}</h1><p className="mt-2 text-[var(--color-text-2)]">{authorFilterActive ? 'Public posts and uploaded videos from this member will appear here.' : 'There are no posts in this feed yet.'}</p>{!authorFilterActive && <button type="button" onClick={() => openComposer()} className="mt-5 min-h-11 rounded-lg bg-[#F5B800] px-5 font-bold text-[#080E1A]">Create a post</button>}</section>}
        <section ref={continuationSentinel} className="min-h-20 py-6 text-center text-sm text-[#94A3B8]" aria-live="polite">{systemFocusActive ? <Link to="/" className="font-bold text-[#F5B800] hover:underline">Continue to the full civic feed</Link> : loadingContinuation ? <FeedLoadingIndicator ariaLabel="Loading more posts" /> : continuationError ? <><p>{continuationError}</p><button type="button" className="mt-3 min-h-11 rounded-lg border border-[#F5B800] px-5 font-bold text-[#F5B800]" onClick={() => void loadContinuation()}>Try again</button></> : hasMoreFeed || hasPreviouslySeen ? null : <p>You are caught up with the available feed.</p>}</section>
    </FeedPageFrame>
    {commentsVideo && <VideoCommentsPanel videoId={commentsVideo.video_id} videoCaption={commentsVideo.caption} open onClose={closeComments} />}
    {commentsPost && <PostCommentsPanel post={commentsPost} open onClose={() => setCommentsPostId(null)} onReply={(replyCount) => updatePost({ ...commentsPost, reply_count: replyCount })} />}
    {commentsGovernment && <OfficialCommentsPanel item={commentsGovernment} open onClose={() => setCommentsGovernmentId('')} onComment={(commentCount) => updateGovernment({ ...commentsGovernment, comment_count: commentCount })} />}
    <FeedPreferencesPanel open={preferencesOpen} authenticated={isAuthenticated} value={feedPreferences} onClose={() => setPreferencesOpen(false)} onSave={saveFeedPreferences} />
    <PostComposerModal open={composerOpen} initialAction={composerAction} onClose={closeComposer} onPublished={(postId, kind, proposalSlug) => void insertPublishedItem(postId, kind, proposalSlug)} />
  </>;
}













