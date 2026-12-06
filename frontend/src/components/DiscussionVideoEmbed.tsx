import { useState } from 'react';
import { ExternalLink, Play } from 'lucide-react';
import type { DiscussionVideoLink } from '../api/civic';
import { getApiBaseUrl } from '../api/client';
import { getOfficialEmbedUrl, getProviderLabel, getProviderPrivacyUrl } from '../features/watch/providers';

export default function DiscussionVideoEmbed({ video, title, postId }: { video: DiscussionVideoLink; title: string; postId?: number }) {
  const [consented, setConsented] = useState(false);
  const [posterFailed, setPosterFailed] = useState(false);
  const embedUrl = getOfficialEmbedUrl(video);
  const providerLabel = video.provider === 'instagram' ? 'Instagram' : getProviderLabel(video.provider);
  const posterUrl = video.provider === 'youtube' && postId ? `${getApiBaseUrl()}/videos/community/${postId}/poster` : '';
  const facebookParts = (() => {
    try { return new URL(video.canonical_url).pathname.split('/').filter(Boolean); } catch { return []; }
  })();
  const isFacebookPost = video.provider === 'facebook' && (facebookParts.includes('posts')
    || (facebookParts[0] === 'share' && (facebookParts.length === 2 || facebookParts[1] === 'p')));
  if (isFacebookPost) return <a className="mt-4 flex min-h-24 items-center justify-between gap-4 rounded-card border border-[#1877f2]/30 bg-[#1877f2]/10 p-5 text-left outline-none transition hover:border-[#1877f2]/60 focus-visible:ring-4 focus-visible:ring-[#1877f2]/30" href={video.canonical_url} target="_blank" rel="noopener noreferrer">
    <span><span className="block text-xs font-bold uppercase tracking-widest text-[#1877f2]">Facebook post</span><span className="mt-1 block font-semibold text-text-1">Open the shared post on Facebook</span><span className="mt-1 block text-sm text-text-2">Facebook may ask you to sign in.</span></span>
    <ExternalLink className="h-6 w-6 shrink-0 text-[#1877f2]" aria-hidden="true" />
  </a>;
  if (!embedUrl) return <a className="mt-4 inline-flex min-h-11 items-center text-accent-text underline" href={video.canonical_url} target="_blank" rel="noopener noreferrer">Open on {providerLabel}</a>;
  return <div className="mt-5 overflow-hidden rounded-card border border-border bg-[#111827] text-white"><div className="relative aspect-video">
    {consented ? <iframe className="absolute inset-0 h-full w-full" src={embedUrl} title={title} referrerPolicy="strict-origin-when-cross-origin" allow="accelerometer; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share" allowFullScreen /> : <div className="absolute inset-0 grid place-content-center overflow-hidden bg-gradient-to-b from-slate-800 to-slate-950 p-6 text-center">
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

