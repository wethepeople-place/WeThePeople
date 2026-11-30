import { useCallback, useEffect, useRef, useState } from 'react';
import { Bookmark, Check, ChevronDown, ExternalLink, Heart, MessageCircle, Pause, Play, Search, SquarePen, Volume2, VolumeX, X, Zap } from 'lucide-react';
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom';

import { getApiBaseUrl } from '../api/client';
import { fetchPublicDiscussions, type PublicDiscussionPost } from '../api/civic';
import { fetchIssueAgenda, type AgendaIssue } from '../api/issues';
import CommunityFeedPost from '../components/CommunityFeedPost';
import PostCommentsPanel from '../components/PostCommentsPanel';
import PostComposerModal from '../components/PostComposerModal';
import ShareButton from '../components/ShareButton';
import VideoCommentsPanel from '../components/VideoCommentsPanel';
import { useAuth } from '../contexts/AuthContext';
import { getOfficialEmbedUrl, getProviderLabel, getProviderPrivacyUrl, getValidatedProvider } from '../features/watch/providers';

type Video = {
  video_id: string; content_origin?: 'reviewed' | 'community'; creator_label: string; caption: string; transcript: string | null;
  media_url: string; published_at: string;
  delivery: Delivery | null;
  accessibility: Accessibility | null;
  source: { url: string; publisher: string }; issue: { slug: string; title: string };
  bills: Array<{ bill_id: string; title: string | null }>;
  discussion_post_id: number | null;
  like_count: number; discussion_count: number; liked: boolean; saved: boolean;
};
type Feed = { videos: Video[]; next_cursor: string | null; has_more: boolean };

type AgendaFallback = {
  kind: 'agenda'; key: string; slug: string; title: string; summary: string | null;
  evidenceNote: string | null; billCount: number;
};
type BillFallback = {
  kind: 'bill'; key: string; billId: string; title: string; latestAction: string | null;
  latestActionDate: string | null;
};
type CivicFallback = AgendaFallback | BillFallback;

type Delivery = {
  mode: 'official_embed' | 'hosted_video' | 'link_out'; provider: string | null;
  provider_video_id: string | null; canonical_url: string; source_label: string | null;
  poster_url?: string | null;
  development_only: boolean;
};

type Accessibility = {
  text_kind: 'overview' | 'transcript'; official_transcript_url: string;
  official_transcript_label: string; overview_points?: string[]; development_only: boolean;
};

const DEVELOPMENT_EMBED_AUTHORIZED = import.meta.env.DEV && import.meta.env.VITE_ENABLE_DEVELOPMENT_WATCH_EMBED === 'true';
const DESIGN_SPONSOR_BANNER = '/ad-designs/common-ground-coffee-728x90.png';

function postedDate(value: string) {
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? 'Date unavailable' : new Intl.DateTimeFormat('en-US', { month: 'short', day: 'numeric', year: 'numeric', timeZone: 'UTC' }).format(parsed);
}

function SponsorBanner() {
  return <aside aria-label="Sponsored advertisement preview" className="mx-auto hidden w-full max-w-[728px] md:block">
    <p className="mb-2 text-[10px] font-bold uppercase tracking-[0.18em] text-slate-500">Sponsored preview</p>
    <img src={DESIGN_SPONSOR_BANNER} width="728" height="90" alt="Common Ground Coffee — sponsor design preview" className="h-[90px] w-full rounded-xl border border-white/10 object-cover shadow-lg shadow-black/20" />
  </aside>;
}

function WatchQuickComposer({ onOpen }: { onOpen: () => void }) {
  return <aside className="mx-auto w-[calc(100%-2rem)] max-w-3xl rounded-2xl border border-white/15 bg-slate-900/95 p-3 text-white shadow-2xl shadow-black/40 backdrop-blur" aria-label="Create a civic post">
    <button type="button" className="flex min-h-12 w-full min-w-0 items-center gap-3 rounded-full bg-white/10 px-4 text-left text-sm font-semibold text-slate-200 outline-none transition hover:bg-white/15 focus-visible:ring-4 focus-visible:ring-amber-300/70 sm:text-base" onClick={onOpen}>
      <span className="grid h-9 w-9 shrink-0 place-content-center rounded-full bg-amber-300 text-slate-950"><SquarePen className="h-5 w-5" aria-hidden="true" /></span>
      <span className="truncate">Share a civic video, image, or thought.</span>
    </button>
  </aside>;
}

function CivicActions({ item, onComments }: { item: Video; onComments: () => void }) {
  return <div className="mt-5 min-w-0">
    <div aria-label={`Actions for ${item.issue.title}`} className="grid grid-cols-3 gap-2 sm:gap-3">
      <Link aria-label={`View ${item.issue.title} Agenda`} className="inline-flex h-12 min-w-0 items-center justify-center rounded-xl border border-white/20 bg-white/10 px-2 text-xs font-bold text-white outline-none hover:bg-white/15 focus-visible:ring-4 focus-visible:ring-amber-300/70 sm:h-14 sm:rounded-2xl sm:px-3 sm:text-base" to={`/issues/${item.issue.slug}`} state={{ returnToVideoId: item.video_id }}><span>View Agenda</span></Link>
      <button type="button" onClick={onComments} aria-label="View comments for this video" className="relative inline-flex h-12 min-w-0 items-center justify-center gap-1 rounded-xl border border-white/20 bg-white/10 px-2 text-xs font-bold text-white outline-none hover:bg-white/15 focus-visible:ring-4 focus-visible:ring-amber-300/70 sm:h-14 sm:gap-2 sm:rounded-2xl sm:px-3 sm:text-base"><MessageCircle className="h-4 w-4 shrink-0 sm:h-5 sm:w-5" /><span>Comments</span><span className="absolute right-1.5 top-1 text-[10px] text-slate-300 sm:static sm:text-base">{item.discussion_count}</span></button>
      <Link aria-label={`ACT on ${item.issue.title}: view related bills`} className="inline-flex h-12 min-w-0 items-center justify-center gap-1 rounded-xl bg-amber-300 px-2 text-xs font-black text-slate-950 outline-none hover:bg-amber-200 focus-visible:ring-4 focus-visible:ring-white/70 sm:h-14 sm:gap-2 sm:rounded-2xl sm:px-3 sm:text-base" to={`/issues/${item.issue.slug}#legislation`} state={{ returnToVideoId: item.video_id }}><Zap className="h-4 w-4 shrink-0 fill-current sm:h-5 sm:w-5" /><span>ACT: Bills</span></Link>
    </div>
    {(item.content_origin !== 'community' || item.bills.length > 0) && <div aria-label="Video sources" className="mt-3 flex flex-wrap gap-3 [&_a]:rounded-full [&_a]:bg-white/90 [&_a]:px-4 [&_a]:py-3 [&_a]:font-bold [&_a]:text-slate-950 [&_a]:outline-none [&_a]:focus-visible:ring-4 [&_a]:focus-visible:ring-amber-300/70">
      {item.content_origin !== 'community' && <a href={item.source.url} target="_blank" rel="noreferrer">{item.source.publisher} <ExternalLink className="inline h-4 w-4" /></a>}
      {item.bills.map((bill) => <Link key={bill.bill_id} to={`/politics/bill/${bill.bill_id}`} state={{ returnToVideoId: item.video_id }}>{bill.bill_id.toUpperCase()}</Link>)}
    </div>}
  </div>;
}

function ActionRail({ item, onChange, onComments }: { item: Video; onChange: (next: Video) => void; onComments: () => void }) {
  const { isAuthenticated, authedFetch } = useAuth();
  const navigate = useNavigate();
  const [busy, setBusy] = useState<'like' | 'save' | ''>('');
  const [message, setMessage] = useState('');
  const buttonClass = 'grid h-11 w-11 place-items-center gap-0.5 rounded-full bg-black/70 p-1.5 text-[10px] font-bold text-white outline-none transition focus-visible:ring-4 focus-visible:ring-amber-300/70 disabled:opacity-60 sm:h-12 sm:w-12 sm:text-xs';
  const signIn = () => navigate(`/login?next=${encodeURIComponent(`/videos/${item.video_id}`)}`);
  const toggle = async (kind: 'like' | 'save') => {
    if (!isAuthenticated) { signIn(); return; }
    setBusy(kind); setMessage('');
    try {
      const active = kind === 'like' ? !item.liked : !item.saved;
      const response = await authedFetch(`${getApiBaseUrl()}/videos/${encodeURIComponent(item.video_id)}/${kind}`, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ active }) });
      if (!response.ok) throw new Error(`Could not update ${kind}.`);
      const state = await response.json();
      onChange({ ...item, ...state });
      setMessage(kind === 'like' ? (state.liked ? 'Video liked.' : 'Like removed.') : (state.saved ? 'Video saved privately.' : 'Video removed from saved.'));
    } catch (reason) { setMessage(reason instanceof Error ? reason.message : 'Action failed.'); }
    finally { setBusy(''); }
  };
  return <aside className="absolute bottom-3 right-2 z-10 flex flex-col gap-2 sm:bottom-5 sm:right-3" aria-label="Video actions">
    <button type="button" className={buttonClass} aria-label={`${item.liked ? 'Unlike' : 'Like'} video, ${item.like_count} likes`} aria-pressed={item.liked} disabled={busy === 'like'} onClick={() => void toggle('like')}><Heart className={`h-5 w-5 ${item.liked ? 'fill-rose-500 text-rose-500' : ''}`} aria-hidden="true" /><span aria-live="polite">{item.like_count}</span></button>
    <button type="button" className={buttonClass} aria-label={`Open comments for this video, ${item.discussion_count} published contributions`} onClick={onComments}><MessageCircle className="h-5 w-5" aria-hidden="true" /><span>{item.discussion_count}</span></button>
    <button type="button" className={buttonClass} aria-label={item.saved ? 'Remove video from private saved collection' : 'Save video privately'} aria-pressed={item.saved} disabled={busy === 'save'} onClick={() => void toggle('save')}><Bookmark className={`h-5 w-5 ${item.saved ? 'fill-white' : ''}`} aria-hidden="true" /><span>Save</span></button>
    <ShareButton rail url={`${window.location.origin}/videos/${item.video_id}`} title={item.caption} text={item.caption} />
    <span className="sr-only" role="status" aria-live="polite">{message}</span>
  </aside>;
}

function WatchStatus({ item }: { item: Video; position: number; total: number }) {
  return <div className="flex flex-wrap items-center gap-2 text-xs font-bold uppercase tracking-widest">
    <span className="rounded-full border border-white/15 px-3 py-1.5 text-slate-400">{item.content_origin === 'community' ? 'Community shared' : 'Reviewed source'}</span>
    <span className="basis-full text-xs font-medium normal-case tracking-normal text-slate-400">Posted {postedDate(item.published_at)}</span>
  </div>;
}

function IssueCategorySelector({ item }: { item: Video }) {
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState('');
  const [issues, setIssues] = useState<AgendaIssue[]>([]);
  const [loading, setLoading] = useState(false);
  useEffect(() => {
    if (!open || issues.length) return;
    setLoading(true);
    fetchIssueAgenda().then((agenda) => setIssues(agenda.items || [])).catch(() => setIssues([])).finally(() => setLoading(false));
  }, [issues.length, open]);
  useEffect(() => {
    if (!open) return;
    const close = (event: KeyboardEvent) => { if (event.key === 'Escape') setOpen(false); };
    window.addEventListener('keydown', close);
    return () => window.removeEventListener('keydown', close);
  }, [open]);
  const filtered = issues.filter((issue) => issue.title.toLowerCase().includes(query.trim().toLowerCase()));
  const choose = (slug = '') => { setOpen(false); setQuery(''); navigate(slug ? `/videos?issue=${encodeURIComponent(slug)}` : '/videos'); };
  return <>
    <button type="button" onClick={() => setOpen(true)} aria-haspopup="dialog" aria-expanded={open} aria-label={`Choose another issue; current issue ${item.issue.title}`} className="mt-4 inline-flex max-w-full items-center gap-2 rounded-xl px-2 py-1 text-left text-amber-300 outline-none hover:bg-amber-300/10 hover:text-amber-200 focus-visible:ring-4 focus-visible:ring-amber-300/70">
      <span className="text-xs font-black uppercase tracking-[0.2em] text-slate-400">Issue</span><span className="truncate text-lg font-black uppercase tracking-wide sm:text-xl">{item.issue.title}</span><ChevronDown className="h-6 w-6 shrink-0" aria-hidden="true" /><span className="hidden text-xs font-bold normal-case tracking-normal text-slate-400 xl:inline">Choose another issue</span>
    </button>
    {open && <div className="fixed inset-0 z-[100] flex items-end justify-center bg-black/75 p-0 md:items-start md:p-6 md:pt-[14vh]" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) setOpen(false); }}>
      <section role="dialog" aria-modal="true" aria-label="Choose an issue for the video feed" className="max-h-[82vh] w-full max-w-xl overflow-hidden rounded-t-3xl border border-white/15 bg-[#0d1422] text-white shadow-2xl md:rounded-3xl">
        <header className="flex items-start justify-between border-b border-white/10 p-5"><div><p className="text-xs font-black uppercase tracking-[0.2em] text-amber-300">Video topics</p><h2 className="mt-1 text-2xl font-black">Choose an issue</h2><p className="mt-1 text-sm text-slate-400">The feed will show videos about your selection.</p></div><button type="button" onClick={() => setOpen(false)} aria-label="Close issue picker" className="grid min-h-11 min-w-11 place-content-center rounded-full bg-white/10 outline-none hover:bg-white/15 focus-visible:ring-4 focus-visible:ring-amber-300/70"><X className="h-5 w-5" /></button></header>
        <div className="p-5"><label className="flex min-h-12 items-center gap-3 rounded-2xl border border-white/15 bg-white/10 px-4 font-bold"><Search className="h-5 w-5 text-amber-300" /><span className="sr-only">Find an issue</span><input autoFocus value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Find an issue" className="min-w-0 flex-1 bg-transparent text-base text-white outline-none placeholder:text-slate-400" /></label>
          <div className="mt-4 max-h-[52vh] space-y-2 overflow-y-auto pr-1"><button type="button" onClick={() => choose()} className="flex min-h-14 w-full items-center justify-between rounded-2xl border border-white/10 bg-white/[.06] px-4 text-left text-base font-black hover:bg-white/10"><span>All issues</span></button>{loading && <p className="p-4 text-sm text-slate-400">Loading issues…</p>}{!loading && filtered.map((issue) => <button key={issue.slug} type="button" aria-label={`${issue.title}${issue.slug === item.issue.slug ? ' (current issue)' : ''}`} onClick={() => choose(issue.slug)} className={`flex min-h-14 w-full items-center justify-between gap-3 rounded-2xl border px-4 text-left text-base font-black ${issue.slug === item.issue.slug ? 'border-amber-300/50 bg-amber-300/10 text-amber-200' : 'border-white/10 bg-white/[.06] hover:bg-white/10'}`}><span>{issue.title}</span>{issue.slug === item.issue.slug && <Check className="h-5 w-5 shrink-0 text-amber-300" />}</button>)}{!loading && issues.length > 0 && filtered.length === 0 && <p className="p-4 text-sm text-slate-300">No issue matches “{query}”.</p>}</div>
        </div>
      </section>
    </div>}
  </>;
}

function NarrativePanel({ item, dark = false }: { item: Video; dark?: boolean }) {
  if (!item.transcript && !item.accessibility?.official_transcript_url) return null;
  const label = item.accessibility?.text_kind === 'overview' ? 'Overview' : 'Transcript';
  const overviewPoints = item.accessibility?.text_kind === 'overview' ? item.accessibility.overview_points || [] : [];
  return <details className={`mt-4 rounded-xl p-4 ${dark ? 'bg-black/70' : 'bg-white/10'}`} open>
    <summary className="cursor-pointer font-semibold">{label}</summary>
    {overviewPoints.length > 0
      ? <ul className="mt-3 list-disc space-y-2 pl-5 leading-6 text-slate-100">{overviewPoints.map((point) => <li key={point}>{point}</li>)}</ul>
      : item.transcript && <p className="mt-2 leading-7 text-slate-100">{item.transcript}</p>}
    {item.accessibility?.official_transcript_url && <a className="mt-3 inline-block font-semibold text-amber-300 underline" href={item.accessibility.official_transcript_url} target="_blank" rel="noreferrer">{item.accessibility.official_transcript_label} <ExternalLink className="inline h-4 w-4" /></a>}
  </details>;
}

function OfficialEmbedCard({ item, active, embed, position, total, onChange, onComments }: { item: Video; active: boolean; embed: Delivery; position: number; total: number; onChange: (next: Video) => void; onComments: () => void }) {
  const [failed, setFailed] = useState(false);
  const [posterFailed, setPosterFailed] = useState(false);
  const provider = getValidatedProvider(embed);
  const embedUrl = getOfficialEmbedUrl(embed);
  const playerLoaded = active;
  if (!provider || !embedUrl) return <LinkOutCard item={item} delivery={embed} position={position} total={total} onChange={onChange} onComments={onComments} />;
  const providerLabel = getProviderLabel(provider);
  const privacyLine = `Playing connects to ${providerLabel}`;
  const posterUrl = embed.poster_url?.startsWith('/videos/') ? `${getApiBaseUrl()}${embed.poster_url}` : embed.poster_url;
  return <article data-video-id={item.video_id} className="snap-start border-b border-white/10 bg-[#070b14] text-white lg:min-h-screen" aria-current={active ? 'true' : undefined} aria-label={`${item.creator_label}. ${item.caption}`}>
    <div className="mx-auto max-w-7xl px-3 pb-10 pt-5 sm:px-4 lg:flex lg:min-h-screen lg:flex-col lg:justify-center lg:gap-8 lg:px-8 lg:py-8">
      <div className="grid w-full items-center gap-4 lg:grid-cols-[minmax(320px,0.82fr)_minmax(340px,1fr)] lg:gap-6 lg:pt-16">
      <div data-video-autoplay-id={item.video_id} className="order-2 relative mx-auto aspect-[9/16] max-h-[72vh] w-full max-w-md overflow-hidden rounded-2xl border border-white/15 bg-[#111827] text-center shadow-2xl shadow-black/40 sm:rounded-3xl lg:order-1">
        <ActionRail item={item} onChange={onChange} onComments={onComments} />
        {playerLoaded && !failed ? <iframe
          className="absolute inset-0 h-full w-full"
          src={embedUrl}
          title={`${item.caption} — ${embed.source_label}`}
          referrerPolicy="strict-origin-when-cross-origin"
          allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share"
          allowFullScreen
          onError={() => setFailed(true)}
        /> : <div className="absolute inset-0 flex flex-col items-center justify-center overflow-hidden bg-gradient-to-b from-slate-800 to-slate-950 p-8">
          {posterUrl && !posterFailed && <img src={posterUrl} alt="" aria-hidden="true" className="absolute inset-0 h-full w-full object-cover" onError={() => setPosterFailed(true)} />}
          <div className="absolute inset-0 bg-gradient-to-b from-black/45 via-black/60 to-black/90" />
          <div className="relative z-[1] flex flex-col items-center">
          <p className="text-sm font-bold uppercase tracking-widest text-amber-300">{embed.source_label || providerLabel}</p>
          <h2 className="mt-3 line-clamp-3 text-2xl font-bold">{failed ? 'Inline player unavailable' : item.caption}</h2>
          {active && !failed && <p className="mt-5 rounded-full bg-white/10 px-4 py-2 text-sm font-bold text-white">Starting muted…</p>}
          <p className="mt-5 text-sm text-slate-300">{privacyLine}. <a className="text-amber-300 underline" href={getProviderPrivacyUrl(provider)} target="_blank" rel="noreferrer">Privacy details</a></p>
          {!active && <p className="mt-4 text-slate-400">Scroll here to start this video muted.</p>}
          </div>
        </div>}
      </div>
      <div className="contents lg:order-2 lg:block lg:min-w-0 lg:py-6">
        <div className="order-1 min-w-0 pb-2 pt-1">
          <WatchStatus item={item} position={position} total={total} />
          <IssueCategorySelector item={item} />
          <h1 className="mt-3 text-2xl font-bold leading-tight sm:text-4xl">{item.caption}</h1>
        </div>
        <div className="order-3 min-w-0">
          <CivicActions item={item} onComments={onComments} />
          <NarrativePanel item={item} />
        </div>
      </div>
      </div>
      <div className="mt-12 hidden pb-8 md:block"><SponsorBanner /></div>
    </div>
  </article>;
}

function LinkOutCard({ item, delivery, position, total, onChange, onComments }: { item: Video; delivery: Delivery; position: number; total: number; onChange: (next: Video) => void; onComments: () => void }) {
  return <article data-video-id={item.video_id} className="min-h-screen snap-start bg-[#070b14] text-white" aria-label={`${item.creator_label}. ${item.caption}`}>
    <div className="relative mx-auto flex min-h-screen max-w-5xl flex-col justify-center px-4 py-8 pr-24 sm:px-8 sm:pr-28">
      <ActionRail item={item} onChange={onChange} onComments={onComments} />
      <WatchStatus item={item} position={position} total={total} />
      <IssueCategorySelector item={item} />
      <p className="mt-3 text-sm font-bold uppercase tracking-widest text-slate-400">{delivery.development_only ? 'Development Watch fixture' : item.content_origin === 'community' ? 'Shared by a community member' : 'Reviewed production source'}</p>
      <h1 className="mt-3 text-2xl font-bold sm:text-4xl">{item.caption}</h1>
      <p className="mt-4 leading-7 text-slate-300">Inline playback is unavailable. The overview, official transcript, source, and civic context remain available.</p>
      <NarrativePanel item={item} />
      <CivicActions item={item} onComments={onComments} />
      <div className="mt-12 hidden pb-8 md:block"><SponsorBanner /></div>
    </div>
  </article>;
}

function NativeVideoCard({ item, active, reducedMotion, onActive, position, total, onChange, onComments }: { item: Video; active: boolean; reducedMotion: boolean; onActive: () => void; position: number; total: number; onChange: (next: Video) => void; onComments: () => void }) {
  const video = useRef<HTMLVideoElement>(null);
  const [muted, setMuted] = useState(true);
  const [manualPause, setManualPause] = useState(false);
  const [unavailable, setUnavailable] = useState(false);
  useEffect(() => {
    const node = video.current;
    if (!node) return;
    if (active && !reducedMotion && !manualPause && !document.hidden) void node.play().catch(() => setManualPause(true));
    else node.pause();
  }, [active, reducedMotion, manualPause]);
  return <article data-video-id={item.video_id} className="relative min-h-screen snap-start overflow-hidden bg-[#070b14] text-white" aria-label={`${item.creator_label}. ${item.caption}`}>
    <ActionRail item={item} onChange={onChange} onComments={onComments} />
    {!unavailable ? <video ref={video} data-video-autoplay-id={item.video_id} className="absolute inset-0 h-full w-full object-cover" src={item.media_url} muted={muted} loop playsInline preload={active ? 'auto' : 'metadata'} onError={() => setUnavailable(true)} onClick={onActive} /> :
      <div className="absolute inset-0 grid place-content-center p-8 text-center" role="alert"><h2 className="text-2xl font-bold">Video unavailable</h2><p className="mt-2 text-slate-300">The transcript and official evidence remain available.</p></div>}
    <div className="absolute inset-0 bg-gradient-to-t from-black via-black/25 to-black/10" />
    <div className="absolute inset-x-0 bottom-0 mx-auto max-w-4xl p-6 pb-12 sm:p-10">
      <WatchStatus item={item} position={position} total={total} />
      <IssueCategorySelector item={item} />
      <p className="mt-3 text-sm font-bold uppercase tracking-widest text-slate-300">Development Watch fixture</p>
      <h1 className="mt-3 text-2xl font-bold sm:text-4xl">{item.caption}</h1>
      <NarrativePanel item={item} dark />
      <div className="mt-5 flex flex-wrap gap-3">
        <button className="rounded-full bg-white px-4 py-3 font-bold text-slate-950" onClick={() => { onActive(); setManualPause((v) => !v); }}>{active && !manualPause ? <Pause className="inline h-4 w-4" /> : <Play className="inline h-4 w-4" />} <span className="ml-1">{active && !manualPause ? 'Pause' : 'Play'}</span></button>
        <button className="rounded-full bg-white px-4 py-3 font-bold text-slate-950" onClick={() => setMuted((v) => !v)}>{muted ? <VolumeX className="inline h-4 w-4" /> : <Volume2 className="inline h-4 w-4" />} <span className="ml-1">{muted ? 'Unmute' : 'Mute'}</span></button>
        <CivicActions item={item} onComments={onComments} />
      </div>
    </div>
  </article>;
}

function VideoCard(props: { item: Video; active: boolean; reducedMotion: boolean; onActive: () => void; onChange: (next: Video) => void; onComments: () => void; position: number; total: number }) {
  const delivery = props.item.delivery;
  if (delivery?.mode === 'official_embed') {
    const authorized = (!delivery.development_only || DEVELOPMENT_EMBED_AUTHORIZED)
      && Boolean(getOfficialEmbedUrl(delivery));
    return authorized
      ? <OfficialEmbedCard item={props.item} active={props.active} embed={delivery} position={props.position} total={props.total} onChange={props.onChange} onComments={props.onComments} />
      : <LinkOutCard item={props.item} delivery={delivery} position={props.position} total={props.total} onChange={props.onChange} onComments={props.onComments} />;
  }
  if (delivery?.mode === 'link_out') return <LinkOutCard item={props.item} delivery={delivery} position={props.position} total={props.total} onChange={props.onChange} onComments={props.onComments} />;
  return <NativeVideoCard {...props} />;
}

function CivicFallbackCard({ item }: { item: CivicFallback }) {
  if (item.kind === 'agenda') return <article data-feed-id={item.key} className="min-h-screen snap-start bg-[#0b1220] text-white">
    <div className="mx-auto flex min-h-screen max-w-3xl flex-col justify-center px-6 py-24">
      <p className="text-xs font-bold uppercase tracking-[0.2em] text-amber-300">Civic context · Agenda issue</p>
      <h2 className="mt-4 text-3xl font-bold sm:text-5xl">{item.title}</h2>
      {item.summary && <p className="mt-5 text-lg leading-8 text-slate-200">{item.summary}</p>}
      {item.evidenceNote && <p className="mt-5 rounded-2xl bg-white/10 p-5 leading-7 text-slate-100"><span className="font-bold text-amber-300">Reviewed evidence:</span> {item.evidenceNote}</p>}
      <p className="mt-4 text-sm text-slate-400">{item.billCount} linked {item.billCount === 1 ? 'bill' : 'bills'} in WTP.</p>
      <Link className="mt-7 inline-flex min-h-12 w-fit items-center rounded-full bg-amber-300 px-6 font-bold text-slate-950" to={`/issues/${item.slug}`}>View Agenda</Link>
    </div>
  </article>;
  return <article data-feed-id={item.key} className="min-h-screen snap-start bg-[#111827] text-white">
    <div className="mx-auto flex min-h-screen max-w-3xl flex-col justify-center px-6 py-24">
      <p className="text-xs font-bold uppercase tracking-[0.2em] text-sky-300">Civic context · Legislation</p>
      <h2 className="mt-4 text-3xl font-bold sm:text-5xl">{item.title}</h2>
      <p className="mt-4 font-semibold text-amber-300">{item.billId.toUpperCase()}</p>
      {item.latestAction && <p className="mt-5 rounded-2xl bg-white/10 p-5 leading-7 text-slate-100"><span className="font-bold">Latest official action:</span> {item.latestAction}</p>}
      {item.latestActionDate && <p className="mt-3 text-sm text-slate-400">Action date: {item.latestActionDate}</p>}
      <Link className="mt-7 inline-flex min-h-12 w-fit items-center rounded-full bg-white px-6 font-bold text-slate-950" to={`/politics/bill/${item.billId}`}>Read the bill record</Link>
    </div>
  </article>;
}

const VIDEO_PAGE_SIZE = 6;
const CIVIC_PAGE_SIZE = 10;

export default function WatchVideoPage() {
  const { videoId } = useParams();
  const location = useLocation();
  const selectedIssueSlug = new URLSearchParams(location.search).get('issue') || '';
  const initialVideoId = useRef(videoId || '');
  const initialIssueSlug = useRef(selectedIssueSlug);
  const feedViewportRef = useRef<HTMLElement | null>(null);
  const observerRouteId = useRef('');
  const lastScrolledRouteId = useRef('');
  const navigate = useNavigate();
  const { authedFetch } = useAuth();
  const [videos, setVideos] = useState<Video[]>([]);
  const [posts, setPosts] = useState<PublicDiscussionPost[]>([]);
  const [activeId, setActiveId] = useState(videoId || '');
  const [loaded, setLoaded] = useState(false);
  const [error, setError] = useState('');
  const [continuationError, setContinuationError] = useState('');
  const [nextVideoCursor, setNextVideoCursor] = useState<string | null>(null);
  const [videoCatalogExhausted, setVideoCatalogExhausted] = useState(false);
  const [fallbacks, setFallbacks] = useState<CivicFallback[]>([]);
  const [agendaLoaded, setAgendaLoaded] = useState(false);
  const [billOffset, setBillOffset] = useState(0);
  const [billCatalogExhausted, setBillCatalogExhausted] = useState(false);
  const [loadingContinuation, setLoadingContinuation] = useState(false);
  const [retryKey, setRetryKey] = useState(0);
  const [feedRevision, setFeedRevision] = useState(0);
  const [commentsVideoId, setCommentsVideoId] = useState(() => new URLSearchParams(location.search).get('comments') === '1' ? (videoId || '') : '');
  const [commentsPostId, setCommentsPostId] = useState<number | null>(null);
  const [composerOpen, setComposerOpen] = useState(() => new URLSearchParams(location.search).get('compose') === '1');
  const commentsTrigger = useRef<HTMLElement | null>(null);
  const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const updateVideo = (next: Video) => setVideos((current) => current.map((item) => item.video_id === next.video_id ? next : item));
  const updatePost = (next: PublicDiscussionPost) => setPosts((current) => current.map((item) => item.id === next.id ? next : item));
  const openComposer = () => setComposerOpen(true);
  const closeComposer = () => {
    setComposerOpen(false);
    if (new URLSearchParams(location.search).get('compose') === '1') navigate('/videos', { replace: true });
  };
  const openComments = (item: Video) => {
    commentsTrigger.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    setCommentsVideoId(item.video_id);
  };
  const closeComments = () => {
    setCommentsVideoId('');
    window.setTimeout(() => commentsTrigger.current?.focus(), 0);
  };
  useEffect(() => {
    const controller = new AbortController();
    const loadFeed = async () => {
      feedViewportRef.current?.scrollTo({ top: 0, behavior: 'auto' });
      setLoaded(false);
      setError('');
      const issueFilter = selectedIssueSlug ? `&issue_slug=${encodeURIComponent(selectedIssueSlug)}` : '';
      const [feedResponse, community] = await Promise.all([
        authedFetch(`${getApiBaseUrl()}/videos?limit=${VIDEO_PAGE_SIZE}${issueFilter}`, { signal: controller.signal }),
        fetchPublicDiscussions(selectedIssueSlug || undefined, undefined, 0, 20, 'discussions').catch(() => ({ items: [] as PublicDiscussionPost[] })),
      ]);
      if (!feedResponse.ok) throw new Error('Watch could not load');
      const feed = await feedResponse.json() as Feed;
      let items = feed.videos;
      const requestedId = selectedIssueSlug === initialIssueSlug.current ? initialVideoId.current : '';
      if (requestedId && !items.some((item) => item.video_id === requestedId)) {
        const exactResponse = await authedFetch(`${getApiBaseUrl()}/videos/${encodeURIComponent(requestedId)}`, { signal: controller.signal });
        if (exactResponse.status === 404) throw new Error('This civic video is unavailable.');
        if (!exactResponse.ok) throw new Error('Watch could not load');
        const exact = await exactResponse.json() as Video;
        items = [exact, ...items];
      }
      setVideos(items);
      setPosts(Array.isArray(community?.items) ? community.items : []);
      setNextVideoCursor(feed.next_cursor);
      setVideoCatalogExhausted(!feed.has_more);
      setActiveId(requestedId || items[0]?.video_id || '');
      setLoaded(true);
    };
    void loadFeed().catch((e) => { if (e.name !== 'AbortError') { setError(e.message); setLoaded(true); } });
    return () => controller.abort();
  }, [authedFetch, feedRevision, retryKey, selectedIssueSlug]);
  const appendUniqueVideos = useCallback((incoming: Video[]) => {
    setVideos((current) => {
      const seen = new Set(current.map((item) => item.video_id));
      return [...current, ...incoming.filter((item) => !seen.has(item.video_id))];
    });
  }, []);
  const appendUniqueFallbacks = useCallback((incoming: CivicFallback[]) => {
    setFallbacks((current) => {
      const seen = new Set(current.map((item) => item.key));
      return [...current, ...incoming.filter((item) => !seen.has(item.key))];
    });
  }, []);
  const loadContinuation = useCallback(async () => {
    if (loadingContinuation || billCatalogExhausted) return;
    setLoadingContinuation(true);
    setContinuationError('');
    try {
      if (!videoCatalogExhausted && nextVideoCursor) {
        const issueFilter = selectedIssueSlug ? `&issue_slug=${encodeURIComponent(selectedIssueSlug)}` : '';
        const response = await authedFetch(`${getApiBaseUrl()}/videos?limit=${VIDEO_PAGE_SIZE}&cursor=${encodeURIComponent(nextVideoCursor)}${issueFilter}`);
        if (!response.ok) throw new Error('More civic videos are temporarily unavailable.');
        const page = await response.json() as Feed;
        appendUniqueVideos(page.videos);
        setNextVideoCursor(page.next_cursor);
        setVideoCatalogExhausted(!page.has_more);
        return;
      }
      if (!agendaLoaded) {
        const response = await authedFetch(`${getApiBaseUrl()}/issues`);
        if (!response.ok) throw new Error('Civic issue context is temporarily unavailable.');
        const agenda = await response.json() as { items?: Array<{ slug: string; title: string; summary?: string | null; evidence_note?: string | null; bill_count?: number }> };
        appendUniqueFallbacks((agenda.items || []).map((item) => ({
          kind: 'agenda', key: `agenda:${item.slug}`, slug: item.slug, title: item.title,
          summary: item.summary || null, evidenceNote: item.evidence_note || null, billCount: item.bill_count || 0,
        })));
        setAgendaLoaded(true);
        return;
      }
      const response = await authedFetch(`${getApiBaseUrl()}/politics/bills?limit=${CIVIC_PAGE_SIZE}&offset=${billOffset}`);
      if (!response.ok) throw new Error('Legislation is temporarily unavailable.');
      const page = await response.json() as { total: number; bills?: Array<{ bill_id: string; title?: string | null; latest_action_text?: string | null; latest_action_date?: string | null }> };
      const bills = page.bills || [];
      appendUniqueFallbacks(bills.map((bill) => ({
        kind: 'bill', key: `bill:${bill.bill_id}`, billId: bill.bill_id,
        title: bill.title || bill.bill_id.toUpperCase(), latestAction: bill.latest_action_text || null,
        latestActionDate: bill.latest_action_date || null,
      })));
      const nextOffset = billOffset + bills.length;
      setBillOffset(nextOffset);
      setBillCatalogExhausted(bills.length === 0 || nextOffset >= page.total);
    } catch (reason) {
      setContinuationError(reason instanceof Error ? reason.message : 'More civic material is temporarily unavailable.');
    } finally {
      setLoadingContinuation(false);
    }
  }, [agendaLoaded, appendUniqueFallbacks, appendUniqueVideos, authedFetch, billCatalogExhausted, billOffset, loadingContinuation, nextVideoCursor, selectedIssueSlug, videoCatalogExhausted]);
  useEffect(() => {
    if (!loaded || error || billCatalogExhausted) return;
    if (!videos.length || (videoCatalogExhausted && fallbacks.length === 0)) void loadContinuation();
  }, [billCatalogExhausted, error, fallbacks.length, loadContinuation, loaded, videoCatalogExhausted, videos.length]);
  useEffect(() => {
    if (!videos.length) return;
    const observer = new IntersectionObserver((entries) => { const visible = entries.filter((entry) => entry.isIntersecting).sort((a, b) => b.intersectionRatio - a.intersectionRatio)[0]; if (visible) { const id = (visible.target as HTMLElement).dataset.videoAutoplayId || ''; if (!id) return; setActiveId(id); observerRouteId.current = id; const issueQuery = selectedIssueSlug ? `?issue=${encodeURIComponent(selectedIssueSlug)}` : ''; navigate(`/videos/${id}${issueQuery}`, { replace: true }); } }, { root: feedViewportRef.current, threshold: [0.5] });
    document.querySelectorAll('[data-video-autoplay-id]').forEach((node) => observer.observe(node));
    return () => observer.disconnect();
  }, [videos, navigate, selectedIssueSlug]);
  useEffect(() => {
    if (!loaded || !videoId || !videos.length) return;
    if (observerRouteId.current === videoId) {
      observerRouteId.current = '';
      return;
    }
    if (lastScrolledRouteId.current === videoId) return;
    const requested = Array.from(document.querySelectorAll<HTMLElement>('[data-video-id]')).find((node) => node.dataset.videoId === videoId);
    const feedViewport = requested?.closest<HTMLElement>('[aria-label="Civic video feed"]');
    if (requested && feedViewport) { const composerFirst = requested.previousElementSibling instanceof HTMLElement && requested.previousElementSibling.hasAttribute('data-feed-composer'); feedViewport.scrollTo({ top: composerFirst ? 0 : requested.offsetTop, behavior: 'auto' }); }
    lastScrolledRouteId.current = videoId;
  }, [loaded, videoId, videos]);
  useEffect(() => {
    if (!loaded || !posts.length) return;
    const postId = Number(new URLSearchParams(location.search).get('post'));
    if (!Number.isInteger(postId) || postId < 1) return;
    const requested = document.querySelector<HTMLElement>(`[data-feed-post-id="${postId}"]`);
    const feedViewport = requested?.closest<HTMLElement>('[aria-label="Civic feed"]');
    if (requested && feedViewport) feedViewport.scrollTo({ top: requested.offsetTop, behavior: 'auto' });
  }, [loaded, location.search, posts]);
  if (error) return <main className="flex min-h-screen flex-col items-center justify-center bg-[#070b14] p-8 text-center text-white" role="alert"><h1 className="text-3xl font-black">Watch is temporarily unavailable</h1><p className="mt-3 max-w-lg leading-7 text-slate-300">The video feed could not connect. Your place is not lost—try again, or continue to the agenda.</p><div className="mt-6 flex flex-col gap-3 sm:flex-row"><button type="button" onClick={() => setRetryKey((current) => current + 1)} className="min-h-11 rounded-xl bg-[#dda91f] px-6 font-bold text-slate-950">Try again</button><Link to="/agenda" className="flex min-h-11 items-center justify-center rounded-xl border border-slate-500 px-6 font-bold text-white">Open the agenda</Link></div></main>;
  if (!loaded) return <main className="min-h-screen bg-[#070b14] p-12 text-center text-white">Loading Watch…</main>;
  if (!posts.length && !videos.length && !fallbacks.length && loadingContinuation) return <main className="min-h-screen bg-[#070b14] p-12 text-center text-white">Loading real civic material…</main>;
  if (!posts.length && !videos.length && !fallbacks.length) return <><main className="flex min-h-screen flex-col items-center justify-center gap-4 bg-[#070b14] p-4 text-center text-white"><WatchQuickComposer onOpen={openComposer} /><h1 className="mt-5 text-3xl font-bold">Civic material is temporarily unavailable.</h1><p className="max-w-xl text-slate-300">Nothing synthetic will be inserted. Try the live civic records again.</p><button type="button" className="rounded-full bg-amber-300 px-5 py-3 font-bold text-slate-950" onClick={() => void loadContinuation()}>Try again</button></main><PostComposerModal open={composerOpen} onClose={closeComposer} onPublished={() => setFeedRevision((value) => value + 1)} /></>;
  const commentsVideo = videos.find((item) => item.video_id === commentsVideoId) || null;
  const commentsPost = posts.find((item) => item.id === commentsPostId) || null;
  return <><main ref={feedViewportRef} onScroll={(event) => { const node = event.currentTarget; if (node.scrollHeight - node.scrollTop - node.clientHeight < node.clientHeight * 2) void loadContinuation(); }} className="relative h-[calc(100dvh-52px)] snap-y snap-proximity scroll-pb-[72px] overflow-y-auto overscroll-y-contain bg-[#070b14]" aria-label="Civic feed"><div data-feed-composer className="relative z-20 snap-start py-3 md:absolute md:inset-x-0 md:top-3 md:py-0"><WatchQuickComposer onOpen={openComposer} /></div>{posts.map((item) => <CommunityFeedPost key={`post-${item.id}`} item={item} onChange={updatePost} onComments={() => setCommentsPostId(item.id)} />)}{videos.map((item, index) => <VideoCard key={item.video_id} item={item} active={activeId === item.video_id} reducedMotion={reducedMotion} onActive={() => setActiveId(item.video_id)} onChange={updateVideo} onComments={() => openComments(item)} position={index + 1} total={videos.length} />)}{fallbacks.map((item) => <CivicFallbackCard key={item.key} item={item} />)}{(loadingContinuation || continuationError || billCatalogExhausted) && <section className="snap-start bg-[#070b14] px-6 py-8 text-center text-sm text-slate-300" aria-live="polite">{loadingContinuation ? 'Loading more real civic material…' : continuationError ? <><p>{continuationError} Already-loaded items remain available.</p><button type="button" className="mt-3 rounded-full border border-amber-300 px-4 py-2 font-bold text-amber-300" onClick={() => void loadContinuation()}>Try again</button></> : <><p>You are caught up with the available real feed.</p><Link className="mt-3 inline-block font-bold text-amber-300 underline" to="/agenda">Explore the full Agenda</Link></>}</section>}</main>{commentsVideo && <VideoCommentsPanel videoId={commentsVideo.video_id} videoCaption={commentsVideo.caption} open onClose={closeComments} />}{commentsPost && <PostCommentsPanel post={commentsPost} open onClose={() => setCommentsPostId(null)} onReply={() => setFeedRevision((value) => value + 1)} />}<PostComposerModal open={composerOpen} onClose={closeComposer} onPublished={(postId) => { setFeedRevision((value) => value + 1); navigate(`/videos?post=${postId}`, { replace: true }); }} /></>;
}
