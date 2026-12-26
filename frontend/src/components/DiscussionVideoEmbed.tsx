import { useState } from 'react';
import { ExternalLink, Play } from 'lucide-react';
import type { DiscussionVideoLink } from '../api/civic';
import { getApiBaseUrl } from '../api/client';
import { getOfficialEmbedUrl, getProviderLabel, getProviderPrivacyUrl, getReportedVideoFrameRatio, usesPortraitVideoFrame } from '../features/watch/providers';

export default function DiscussionVideoEmbed({ video, title, postId }: { video: DiscussionVideoLink; title: string; postId?: number }) {
  const [consented, setConsented] = useState(false);
  const [posterFailed, setPosterFailed] = useState(false);
  const embedUrl = getOfficialEmbedUrl(video);
  const providerLabel = video.provider === 'instagram' ? 'Instagram' : getProviderLabel(video.provider);
  const posterUrl = video.provider === 'youtube' && postId ? `${getApiBaseUrl()}/videos/community/${postId}/poster` : '';
  const linkParts = (() => {
    try { return new URL(video.canonical_url).pathname.split('/').filter(Boolean); } catch { return []; }
  })();
  const postProvider = video.provider === 'facebook' && (linkParts.includes('posts')
    || (linkParts[0] === 'share' && (linkParts.length === 2 || linkParts[1] === 'p'))) ? 'Facebook'
    : video.provider === 'instagram' && linkParts.length === 2 && linkParts[0] === 'p' ? 'Instagram'
      : '';
  const isTikTokPhoto = video.provider === 'tiktok' && linkParts.length === 3 && linkParts[1] === 'photo';
  const usesPortraitFrame = usesPortraitVideoFrame(video);
  const frameRatio = getReportedVideoFrameRatio(video);
  if (isTikTokPhoto && embedUrl) return <div className="mt-5 overflow-hidden rounded-card border border-border bg-[#050505] text-white" data-social-post="tiktok-photo">
    <div className="relative mx-auto aspect-[9/16] w-full max-w-[28rem]">
      <iframe className="absolute inset-0 h-full w-full" src={`${embedUrl}&description=1&music_info=1`} title={title} loading="lazy" referrerPolicy="strict-origin-when-cross-origin" allow="autoplay; encrypted-media; fullscreen; picture-in-picture" allowFullScreen />
    </div>
    <a className="flex min-h-11 items-center justify-center gap-2 border-t border-white/15 px-4 text-sm font-bold text-amber-300 underline" href={video.canonical_url} target="_blank" rel="noopener noreferrer">Open the photo post on TikTok<ExternalLink className="h-4 w-4" aria-hidden="true" /></a>
  </div>;
  if (postProvider) return <a className="mt-4 flex min-h-24 items-center justify-between gap-4 rounded-card border border-accent/30 bg-accent/10 p-5 text-left outline-none transition hover:border-accent/60 focus-visible:ring-4 focus-visible:ring-accent/30" href={video.canonical_url} target="_blank" rel="noopener noreferrer">
    <span><span className="block text-xs font-bold uppercase tracking-widest text-accent-text">{postProvider} post</span><span className="mt-1 block font-semibold text-text-1">Open the shared post on {postProvider}</span><span className="mt-1 block text-sm text-text-2">{postProvider} may ask you to sign in.</span></span>
    <ExternalLink className="h-6 w-6 shrink-0 text-accent-text" aria-hidden="true" />
  </a>;
  if (!embedUrl) return <a className="mt-4 inline-flex min-h-11 items-center text-accent-text underline" href={video.canonical_url} target="_blank" rel="noopener noreferrer">Open on {providerLabel}</a>;
  return <div className="mt-5 overflow-hidden rounded-card border border-border bg-[#111827] text-white"><div
    data-feed-scroll-anchor
    className={usesPortraitFrame ? 'relative mx-auto aspect-[9/16] w-full max-w-[28rem] [contain:layout_paint] [overflow-anchor:none]' : 'relative aspect-video [contain:layout_paint] [overflow-anchor:none]'}
    data-video-layout={usesPortraitFrame ? 'portrait' : 'landscape'}
    style={{
      aspectRatio: frameRatio ? `${frameRatio} / 1` : undefined,
      maxWidth: usesPortraitFrame ? `min(28rem, calc(75vh * ${frameRatio ?? 9 / 16}))` : undefined,
    }}
  >
    {consented ? <iframe className="absolute inset-0 h-full w-full" src={embedUrl} title={title} loading="lazy" referrerPolicy="strict-origin-when-cross-origin" allow="autoplay; accelerometer; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share" allowFullScreen /> : <div className="absolute inset-0 grid place-content-center overflow-hidden bg-gradient-to-b from-slate-800 to-slate-950 p-6 text-center">
      {posterUrl && !posterFailed && <img src={posterUrl} alt="" aria-hidden="true" className="absolute inset-0 h-full w-full object-cover" onError={() => setPosterFailed(true)} />}
      <div className="absolute inset-0 bg-gradient-to-b from-black/35 via-black/55 to-black/85" />
      <div className="relative z-[1]">
      <p className="font-semibold">Video shared from {providerLabel}</p>
      <button aria-label={`Play video from ${providerLabel}`} className="mx-auto mt-4 grid h-16 w-16 place-content-center rounded-full bg-white text-slate-950 outline-none transition hover:scale-105 focus-visible:ring-4 focus-visible:ring-amber-300/70" onClick={() => setConsented(true)}><Play className="ml-1 h-7 w-7 fill-current" aria-hidden="true" /></button>
      <p className="mt-3 text-sm text-slate-300">Playing connects to {providerLabel}. <a className="text-amber-300 underline" href={getProviderPrivacyUrl(video.provider as 'youtube' | 'tiktok' | 'facebook')} target="_blank" rel="noreferrer">Privacy details</a></p>
      <a className="mt-3 text-sm text-amber-300 underline" href={video.canonical_url} target="_blank" rel="noopener noreferrer">Open on {providerLabel} instead</a>
      </div>
    </div>}
  </div></div>;
}


