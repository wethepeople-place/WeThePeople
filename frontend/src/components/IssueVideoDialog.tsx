import { type FormEvent, useEffect, useRef, useState } from 'react';
import { Bookmark, BriefcaseBusiness, ExternalLink, Heart, MessageCircle, Play, Users, Vote, X, Zap } from 'lucide-react';
import { Link, useNavigate } from 'react-router-dom';

import { getApiBaseUrl } from '../api/client';
import type { IssueVideo } from '../api/issues';
import { normalizeZip } from '../lib/billActionContext';
import { actPetitionSearchPath } from '../lib/petitionSearch';
import { useAuth } from '../contexts/AuthContext';
import { useProfileZip } from '../hooks/useProfileZip';
import { getOfficialEmbedUrl, getValidatedProvider } from '../features/watch/providers';
import ShareButton from './ShareButton';
import VideoCommentsPanel from './VideoCommentsPanel';

type Props = { video: IssueVideo | null; videos: IssueVideo[]; returnPath: string; onClose: () => void; onChange: (video: IssueVideo) => void; onSelect: (video: IssueVideo) => void };

function postedDate(value?: string) {
  if (!value) return 'Date unavailable';
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? 'Date unavailable' : new Intl.DateTimeFormat('en-US', { month: 'short', day: 'numeric', year: 'numeric', timeZone: 'UTC' }).format(parsed);
}

function posterUrl(video: IssueVideo) {
  const value = video.delivery?.poster_url;
  return value?.startsWith('/') ? `${getApiBaseUrl()}${value}` : value;
}

export default function IssueVideoDialog({ video, videos, returnPath, onClose, onChange, onSelect }: Props) {
  const { isAuthenticated, authedFetch } = useAuth();
  const profileZip = useProfileZip();
  const navigate = useNavigate();
  const [busy, setBusy] = useState('');
  const [message, setMessage] = useState('');
  const [showAllRelated, setShowAllRelated] = useState(false);
  const [representativeZip, setRepresentativeZip] = useState('');
  const [commentsOpen, setCommentsOpen] = useState(false);
  const closeButtonRef = useRef<HTMLButtonElement>(null);
  const contentRef = useRef<HTMLDivElement>(null);
  const onCloseRef = useRef(onClose);
  const commentsOpenRef = useRef(commentsOpen);
  onCloseRef.current = onClose;
  commentsOpenRef.current = commentsOpen;

  useEffect(() => {
    const returnFocusTo = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const before = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    closeButtonRef.current?.focus();
    const close = (event: KeyboardEvent) => {
      if (event.key !== 'Escape') return;
      if (commentsOpenRef.current) {
        commentsOpenRef.current = false;
        setCommentsOpen(false);
        return;
      }
      onCloseRef.current();
    };
    window.addEventListener('keydown', close);
    return () => {
      document.body.style.overflow = before;
      window.removeEventListener('keydown', close);
      window.setTimeout(() => returnFocusTo?.focus(), 0);
    };
  }, []);

  useEffect(() => { setShowAllRelated(false); setCommentsOpen(false); }, [video?.video_id]);
  useEffect(() => {
    if (profileZip) setRepresentativeZip((current) => current || profileZip);
  }, [profileZip]);

  if (!video) return null;

  const openRepresentativeLookup = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const params = new URLSearchParams({ issue: video.issue.slug });
    const validZip = normalizeZip(representativeZip);
    if (validZip) params.set('zip', validZip);
    navigate(`/politics/find-rep?${params.toString()}`);
  };

  const toggle = async (kind: 'like' | 'save') => {
    if (!isAuthenticated) { navigate(`/login?next=${encodeURIComponent(returnPath)}`); return; }
    setBusy(kind); setMessage('');
    try {
      const active = kind === 'like' ? !video.liked : !video.saved;
      const response = await authedFetch(`${getApiBaseUrl()}/videos/${encodeURIComponent(video.video_id)}/${kind}`, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ active }) });
      if (!response.ok) throw new Error(`Could not update ${kind}.`);
      const state = await response.json();
      onChange({ ...video, ...state });
      setMessage(kind === 'like' ? (state.liked ? 'Video liked.' : 'Like removed.') : (state.saved ? 'Video saved.' : 'Video removed from saved.'));
    } catch (reason) { setMessage(reason instanceof Error ? reason.message : 'Action could not be saved.'); }
    finally { setBusy(''); }
  };

  const rawDelivery = video.delivery;
  const normalizedDelivery = rawDelivery ? {
    mode: rawDelivery.mode || 'link_out', provider: rawDelivery.provider,
    provider_video_id: rawDelivery.provider_video_id, canonical_url: rawDelivery.canonical_url || video.source?.url || '',
    source_label: rawDelivery.source_label || video.creator_label, poster_url: rawDelivery.poster_url,
    development_only: Boolean(rawDelivery.development_only),
  } : null;
  const provider = normalizedDelivery ? getValidatedProvider(normalizedDelivery) : null;
  const embedUrl = provider && normalizedDelivery?.mode === 'official_embed' ? getOfficialEmbedUrl(normalizedDelivery) : null;
  const canonicalUrl = normalizedDelivery?.canonical_url || video.source?.url || '';
  const relatedVideos = videos.filter((item) => item.video_id !== video.video_id);
  const visibleRelatedVideos = showAllRelated ? relatedVideos : relatedVideos.slice(0, 5);

  return <div className="fixed inset-0 z-[10000] bg-black/75 p-0 md:p-5" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>
    <section role="dialog" aria-modal="true" aria-labelledby="issue-video-title" className="relative mx-auto grid h-[100dvh] max-h-[100dvh] w-full max-w-7xl grid-rows-1 overflow-hidden bg-[#070b14] text-white shadow-2xl md:h-[calc(100vh-2.5rem)] md:max-h-none md:grid-cols-[minmax(0,1fr)_minmax(340px,420px)] md:grid-rows-1 md:rounded-3xl md:border md:border-white/15">
      <button ref={closeButtonRef} type="button" onClick={onClose} title={`Close and return to ${video.issue.title} agenda`} aria-label={`Close video and return to ${video.issue.title} agenda`} className="absolute right-3 top-3 z-20 grid h-12 w-12 place-items-center rounded-full border border-white/15 bg-slate-900/90 text-white shadow-lg outline-none transition hover:bg-slate-700 focus-visible:ring-4 focus-visible:ring-amber-300/70 sm:right-4 sm:top-4"><X className="h-7 w-7" aria-hidden="true" /></button>
      <div className="flex min-h-0 flex-col overflow-hidden">
        <header className="flex shrink-0 items-center gap-4 border-b border-white/10 px-4 py-3 pr-16 sm:px-6 sm:pr-20">
          <div className="min-w-0"><p className="text-[11px] font-black uppercase tracking-[.14em] text-amber-300">{video.issue.title}</p><h2 id="issue-video-title" className="sr-only">{video.caption}</h2></div>
        </header>
        <div ref={contentRef} className="flex min-h-0 flex-1 flex-col overflow-y-auto">
          <div className="relative grid aspect-video min-h-0 w-full shrink-0 place-content-center overflow-hidden bg-black sm:aspect-auto sm:min-h-[360px] sm:flex-1">
            {embedUrl ? <iframe className="absolute inset-0 h-full w-full" src={embedUrl} title={video.caption} referrerPolicy="strict-origin-when-cross-origin" allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share" allowFullScreen />
              : normalizedDelivery?.mode === 'hosted_video' && video.media_url ? <video className="absolute inset-0 h-full w-full object-contain" src={video.media_url} controls playsInline />
                : <div className="absolute inset-0 flex flex-col items-center justify-center p-8 text-center">{posterUrl(video) && <img src={posterUrl(video)!} alt="" className="absolute inset-0 h-full w-full object-cover opacity-35" />}<div className="absolute inset-0 bg-black/50" /><div className="relative"><p className="font-bold text-slate-200">Playback opens at the original source.</p>{canonicalUrl && <a className="mt-4 inline-flex min-h-11 items-center gap-2 rounded-full bg-white px-5 font-black text-slate-950" href={canonicalUrl} target="_blank" rel="noreferrer">Open video <ExternalLink className="h-4 w-4" /></a>}</div></div>}
          </div>
          <div className="p-4 sm:p-6"><p className="text-sm font-bold uppercase tracking-wider text-amber-300">{video.creator_label}</p><h3 className="mt-2 text-xl font-black sm:text-2xl">{video.caption}</h3><p className="mt-2 text-sm text-slate-400">Topic: {video.issue.title} � Posted {postedDate(video.published_at)}</p>
            <div className="mt-5 flex flex-wrap gap-2">
              <button type="button" disabled={busy === 'like'} aria-pressed={Boolean(video.liked)} onClick={() => void toggle('like')} className="inline-flex min-h-11 items-center gap-2 rounded-full bg-white/10 px-4 font-bold"><Heart className={`h-5 w-5 ${video.liked ? 'fill-rose-500 text-rose-500' : ''}`} />{video.like_count || 0}</button>
              <button type="button" disabled={busy === 'save'} aria-pressed={Boolean(video.saved)} onClick={() => void toggle('save')} className="inline-flex min-h-11 items-center gap-2 rounded-full bg-white/10 px-4 font-bold"><Bookmark className={`h-5 w-5 ${video.saved ? 'fill-white' : ''}`} />Save</button>
              <button type="button" onClick={() => setCommentsOpen(true)} aria-label={`Open ${video.discussion_count || 0} comments for ${video.caption}`} className="inline-flex min-h-11 items-center gap-2 rounded-full bg-white/10 px-4 font-bold outline-none transition hover:bg-white/15 focus-visible:ring-4 focus-visible:ring-amber-300/70"><MessageCircle className="h-5 w-5" />{video.discussion_count || 0}</button>
              <ShareButton url={`${window.location.origin}${returnPath}`} title={video.caption} text={video.caption} />
              <form onSubmit={openRepresentativeLookup} className="flex basis-full flex-col gap-2 rounded-2xl border border-sky-400/25 bg-sky-400/10 p-3 sm:flex-row sm:items-end" aria-label={`Contact representatives about ${video.issue.title}`}>
                <label className="min-w-0 flex-1 text-xs font-bold text-slate-200" htmlFor={`issue-rep-zip-${video.video_id}`}>ZIP code <span className="font-normal text-slate-400">(optional)</span><input id={`issue-rep-zip-${video.video_id}`} type="text" inputMode="numeric" autoComplete="postal-code" maxLength={5} value={representativeZip} onChange={(event) => setRepresentativeZip(event.target.value.replace(/\D/g, '').slice(0, 5))} placeholder="Enter ZIP code" aria-label={`ZIP code for ${video.issue.title} representatives`} className="mt-1 block min-h-11 w-full rounded-xl border border-white/15 bg-[#070b14] px-4 text-base font-semibold text-white outline-none placeholder:text-slate-500 focus-visible:ring-4 focus-visible:ring-sky-300" /></label>
                <button type="submit" className="inline-flex min-h-11 shrink-0 items-center justify-center gap-2 rounded-xl bg-[#0878e8] px-4 font-black text-white shadow-[0_10px_24px_rgba(8,120,232,.25)] outline-none transition hover:bg-[#006edc] focus-visible:ring-4 focus-visible:ring-sky-300" aria-label={`Contact your reps about ${video.issue.title}`}><Users className="h-5 w-5" aria-hidden="true" />Contact your reps about {video.issue.title}</button>
              </form>
              <div className="grid w-full basis-full grid-cols-3 gap-2">
                <Link to={`/issues/${video.issue.slug}`} aria-label={`View ${video.issue.title} agenda`} className="inline-flex min-h-11 min-w-0 items-center justify-center gap-1.5 rounded-md border border-white/10 bg-white/[0.03] px-2 py-2 text-[11px] font-bold text-slate-200 outline-none transition hover:border-white/20 hover:bg-white/[0.07] focus-visible:ring-2 focus-visible:ring-white/50 sm:min-h-[68px] sm:flex-col sm:gap-1 sm:rounded-lg sm:px-4 sm:text-sm"><span className="inline-flex items-center justify-center gap-1.5 sm:gap-2"><Zap className="h-3.5 w-3.5 shrink-0 fill-current sm:h-4 sm:w-4" /><span>Agenda</span></span><span className="hidden w-full text-center text-[11px] font-semibold leading-tight text-slate-400 sm:line-clamp-2">{video.issue.title}</span></Link>
                <Link to={`/jobs?topic=${encodeURIComponent(video.issue.slug)}`} aria-label={`View ${video.issue.title} jobs`} className="inline-flex min-h-11 min-w-0 items-center justify-center gap-1.5 rounded-md border border-white/10 bg-white/[0.03] px-2 py-2 text-[11px] font-bold text-slate-200 outline-none transition hover:border-white/20 hover:bg-white/[0.07] focus-visible:ring-2 focus-visible:ring-white/50 sm:min-h-[68px] sm:flex-col sm:gap-1 sm:rounded-lg sm:px-4 sm:text-sm"><span className="inline-flex items-center justify-center gap-1.5 sm:gap-2"><BriefcaseBusiness className="h-3.5 w-3.5 shrink-0 sm:h-4 sm:w-4" /><span>Jobs</span></span><span className="hidden w-full text-center text-[11px] font-semibold leading-tight text-slate-400 sm:line-clamp-2">{video.issue.title}</span></Link>
                <Link to={actPetitionSearchPath(video.issue.slug, video.issue.title)} aria-label={`Act on ${video.issue.title}`} className="inline-flex min-h-11 min-w-0 items-center justify-center gap-1.5 rounded-md border border-white/10 bg-white/[0.03] px-2 py-2 text-[11px] font-bold text-slate-200 outline-none transition hover:border-white/20 hover:bg-white/[0.07] focus-visible:ring-2 focus-visible:ring-white/50 sm:min-h-[68px] sm:flex-col sm:gap-1 sm:rounded-lg sm:px-4 sm:text-sm"><span className="inline-flex items-center justify-center gap-1.5 sm:gap-2"><Vote className="h-3.5 w-3.5 shrink-0 sm:h-4 sm:w-4" /><span>ACT</span></span><span className="hidden w-full text-center text-[11px] font-semibold leading-tight text-slate-400 sm:line-clamp-2">{video.issue.title}</span></Link>
              </div>
            </div>
            <p className="sr-only" role="status" aria-live="polite">{message}</p>
            <Link className="mt-5 inline-block text-sm font-bold text-amber-300 underline" to={`/videos/${video.video_id}?issue=${encodeURIComponent(video.issue.slug)}`}>View {video.issue.title} video feed</Link>
            {relatedVideos.length > 0 && <section className="mt-8 border-t border-white/10 pt-6" aria-label={`${video.issue.title} video feed`}>
              <div><p className="text-[11px] font-black uppercase tracking-[.14em] text-amber-300">Keep watching</p><h4 className="mt-1 text-lg font-black">{video.issue.title} video feed</h4></div>
              <div className="mt-3 space-y-3">{visibleRelatedVideos.map((item) => {
                const thumbnail = posterUrl(item);
                return <button key={item.video_id} type="button" aria-label={`Watch and discuss: ${item.caption}`} onClick={() => { if (contentRef.current) contentRef.current.scrollTop = 0; onSelect(item); }} className="group grid min-h-24 w-full grid-cols-[7rem_minmax(0,1fr)] overflow-hidden rounded-2xl border border-white/10 bg-white/[.04] text-left outline-none transition hover:border-amber-300/40 hover:bg-white/10 focus-visible:ring-4 focus-visible:ring-amber-300/70">
                  <span className="relative min-h-24 overflow-hidden bg-slate-900">{thumbnail ? <img src={thumbnail} alt="" className="absolute inset-0 h-full w-full object-cover transition duration-300 group-hover:scale-105" /> : <span className="absolute inset-0 bg-gradient-to-br from-slate-700 to-slate-950" />}<span className="absolute inset-0 bg-black/20" /><span className="absolute left-1/2 top-1/2 grid h-9 w-9 -translate-x-1/2 -translate-y-1/2 place-items-center rounded-full bg-white/90 text-slate-950 shadow-lg"><Play className="ml-0.5 h-4 w-4 fill-current" aria-hidden="true" /></span></span>
                  <span className="flex min-w-0 flex-col justify-center px-4 py-3"><span className="line-clamp-2 font-bold leading-5">{item.caption}</span><span className="mt-2 text-xs text-slate-400">{item.creator_label} � Posted {postedDate(item.published_at)}</span><span className="mt-2 text-xs font-black text-amber-300">Play in this viewer</span></span>
                </button>;
              })}</div>
              {relatedVideos.length > 5 && <button type="button" aria-expanded={showAllRelated} onClick={() => setShowAllRelated((current) => !current)} className="mt-3 flex min-h-11 w-full items-center justify-center rounded-xl border border-white/15 bg-white/5 px-4 font-bold text-amber-300 outline-none hover:bg-white/10 focus-visible:ring-4 focus-visible:ring-amber-300/70">{showAllRelated ? 'Show fewer videos' : `Show ${relatedVideos.length - 5} more videos`}</button>}
            </section>}
          </div>
        </div>
      </div>
      <div className="hidden min-h-0 overflow-hidden border-t border-white/10 md:block md:border-l md:border-t-0"><VideoCommentsPanel key={video.video_id} embedded videoId={video.video_id} videoCaption={video.caption} open onClose={onClose} /></div>
    </section>
    {commentsOpen && <div className="md:hidden"><VideoCommentsPanel key={`mobile-comments-${video.video_id}`} fullScreenOnMobile videoId={video.video_id} videoCaption={video.caption} open onClose={() => setCommentsOpen(false)} /></div>}
  </div>;
}


