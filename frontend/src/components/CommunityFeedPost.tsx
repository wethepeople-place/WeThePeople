import { BarChart3, BriefcaseBusiness, Expand, Play, X, Zap } from 'lucide-react';
import { useState } from 'react';
import { Link } from 'react-router-dom';

import { setDiscussionBookmark, setDiscussionReaction, type PublicDiscussionPost } from '../api/civic';
import { getApiBaseUrl } from '../api/client';
import { useAuth } from '../contexts/AuthContext';
import { getOfficialEmbedUrl } from '../features/watch/providers';
import FeedActionBar from './FeedActionBar';
import FeedTopicPicker, { type FeedTopic } from './FeedTopicPicker';
import PostOptionsMenu from './PostOptionsMenu';

type Props = { item: PublicDiscussionPost; topics: FeedTopic[]; onChange: (next: PublicDiscussionPost) => void; onDeleted: () => void; onComments: () => void };

function postedDate(value: string) {
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? 'Date unavailable' : new Intl.DateTimeFormat('en-US', { month: 'short', day: 'numeric', year: 'numeric', timeZone: 'UTC' }).format(parsed);
}

type SocialVideoPreview = {
  url: string;
  provider: 'TikTok' | 'YouTube';
  posterPath: 'tiktok' | 'youtube';
  embedUrl: string | null;
};

function socialVideoFrom(item: PublicDiscussionPost): SocialVideoPreview | null {
  if (item.video_link?.provider === 'tiktok') {
    return { url: item.video_link.canonical_url, provider: 'TikTok', posterPath: 'tiktok', embedUrl: getOfficialEmbedUrl(item.video_link) };
  }
  if (item.video_link?.provider === 'youtube') {
    return { url: item.video_link.canonical_url, provider: 'YouTube', posterPath: 'youtube', embedUrl: null };
  }
  const tiktok = item.body.match(/https:\/\/(?:www\.|m\.|vm\.|vt\.)?tiktok\.com\/[^\s<]+/i)?.[0];
  if (tiktok) {
    const url = tiktok.replace(/[),.;!?]+$/, '');
    const providerVideoId = url.match(/\/video\/(\d{15,25})(?:[/?#]|$)/)?.[1] || null;
    const embedUrl = providerVideoId ? getOfficialEmbedUrl({ provider: 'tiktok', provider_video_id: providerVideoId, canonical_url: url }) : null;
    return { url, provider: 'TikTok', posterPath: 'tiktok', embedUrl };
  }
  const youtube = item.body.match(/https:\/\/(?:(?:www\.|m\.)?youtube\.com\/(?:watch\?[^\s<]+|shorts\/[^\s<]+|embed\/[^\s<]+)|youtu\.be\/[^\s<]+)/i)?.[0];
  return youtube ? { url: youtube.replace(/[),.;!?]+$/, ''), provider: 'YouTube', posterPath: 'youtube', embedUrl: null } : null;
}

export default function CommunityFeedPost({ item, topics, onChange, onDeleted, onComments }: Props) {
  const { isAuthenticated } = useAuth();
  const [busy, setBusy] = useState('');
  const [expanded, setExpanded] = useState(false);
  const [socialPosterFailed, setSocialPosterFailed] = useState(false);
  const [playingSocialVideo, setPlayingSocialVideo] = useState(false);
  const [resolvedSocialEmbedUrl, setResolvedSocialEmbedUrl] = useState<string | null>(null);
  const [resolvingSocialVideo, setResolvingSocialVideo] = useState(false);
  const [socialVideoError, setSocialVideoError] = useState(false);
  const issue = item.attachments.find((attachment) => attachment.type === 'issue');
  const bill = item.attachments.find((attachment) => attachment.type === 'bill');
  const liked = item.viewer_reactions?.includes('like');
  const disliked = item.viewer_reactions?.includes('disagree');
  const shareUrl = `${window.location.origin}/videos?post=${item.id}`;
  const imageUrl = item.image?.url.startsWith('/') ? `${getApiBaseUrl()}${item.image.url}` : item.image?.url;
  const socialVideo = socialVideoFrom(item);
  const visibleBody = socialVideo && item.body.trim() === socialVideo.url ? '' : item.body;
  const socialPosterUrl = socialVideo ? `${getApiBaseUrl()}/videos/${socialVideo.posterPath}/poster?url=${encodeURIComponent(socialVideo.url)}` : '';
  const socialEmbedUrl = socialVideo?.embedUrl || resolvedSocialEmbedUrl;
  const requireLogin = () => { window.location.assign(`/login?next=${encodeURIComponent('/videos')}`); };

  const playSocialVideo = async () => {
    if (!socialVideo || socialVideo.provider !== 'TikTok') return;
    let embedUrl = socialEmbedUrl;
    if (!embedUrl) {
      setResolvingSocialVideo(true);
      setSocialVideoError(false);
      try {
        const response = await fetch(`${getApiBaseUrl()}/videos/tiktok/resolve?url=${encodeURIComponent(socialVideo.url)}`);
        if (!response.ok) throw new Error('TikTok video unavailable');
        const delivery = await response.json() as { provider: string; provider_video_id: string; canonical_url: string };
        embedUrl = getOfficialEmbedUrl(delivery);
        if (!embedUrl) throw new Error('Invalid TikTok video');
        setResolvedSocialEmbedUrl(embedUrl);
      } catch {
        setSocialVideoError(true);
        return;
      } finally {
        setResolvingSocialVideo(false);
      }
    }
    setPlayingSocialVideo(true);
  };

  const toggleReaction = async (reaction: 'like' | 'disagree') => {
    if (!isAuthenticated) { requireLogin(); return; }
    setBusy(reaction);
    try {
      const enabled = reaction === 'like' ? !liked : !disliked;
      const result = await setDiscussionReaction(item.id, reaction, enabled);
      const remaining = item.viewer_reactions.filter((value) => value !== reaction);
      onChange({ ...item, reactions: result.reactions, viewer_reactions: result.enabled ? [...remaining, reaction] : remaining });
    } finally { setBusy(''); }
  };
  const toggleSave = async () => {
    if (!isAuthenticated) { requireLogin(); return; }
    setBusy('save');
    try { const result = await setDiscussionBookmark(item.id, !item.viewer_bookmarked); onChange({ ...item, viewer_bookmarked: result.bookmarked }); }
    finally { setBusy(''); }
  };

  const action = bill
    ? { to: `/politics/bill/${bill.reference_id}`, label: `Act on ${bill.label || bill.reference_id.toUpperCase()}` }
    : issue
      ? { to: `/issues/${issue.reference_id}`, label: `View ${issue.label || issue.reference_id} agenda` }
      : null;

  return <>
    <article data-feed-post-id={item.id} className="scroll-mt-28 overflow-hidden rounded-xl border border-[#263042] bg-[#161C28] text-[#F1F5F9] shadow-[0_16px_40px_rgba(0,0,0,.16)]">
      <div className="p-4 sm:p-5">
        <div className="flex items-start justify-between gap-3">
          {issue ? <FeedTopicPicker currentTopic={{ slug: issue.reference_id, title: issue.label || issue.reference_id }} topics={topics} /> : <span />}
          <PostOptionsMenu
            postId={item.id}
            body={item.body}
            currentTopic={issue ? { slug: issue.reference_id, title: issue.label || issue.reference_id } : null}
            topics={topics}
            shareUrl={shareUrl}
            isOwner={Boolean(item.viewer_is_author)}
            hasMedia={Boolean(item.image || item.video_link)}
            onChanged={(updated) => onChange(updated)}
            onDeleted={onDeleted}
          />
        </div>

        <div className="mt-2 flex items-center gap-3">
          <div aria-hidden="true" className="grid h-9 w-9 shrink-0 place-content-center rounded-full bg-[#F5B800] text-sm font-bold text-[#080E1A]">{item.author.display_name.slice(0, 1).toUpperCase()}</div>
          <div className="min-w-0"><p className="truncate text-sm font-bold">{item.author.display_name}</p><p className="text-[11px] text-[#94A3B8]">Community post - {postedDate(item.created_at)}</p></div>
        </div>

        {visibleBody && <p className="mt-4 whitespace-pre-wrap text-[15px] leading-6 text-[#F1F5F9] sm:text-base">{visibleBody}</p>}

        {socialVideo?.provider === 'TikTok' ? <div className="relative mt-4 aspect-video overflow-hidden rounded-lg border border-[#263042] bg-gradient-to-br from-[#15171F] via-[#090A0F] to-[#22131C]">
          {playingSocialVideo && socialEmbedUrl ? <iframe className="absolute inset-0 h-full w-full" src={socialEmbedUrl} title={`TikTok video shared by ${item.author.display_name}`} referrerPolicy="strict-origin-when-cross-origin" allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share" allowFullScreen /> : <>
            <button type="button" disabled={resolvingSocialVideo} onClick={() => void playSocialVideo()} aria-label={resolvingSocialVideo ? 'Loading TikTok video' : 'Play TikTok video'} className="absolute inset-0 block h-full w-full outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-[#38BDF8] disabled:cursor-wait">
              {!socialPosterFailed && <img src={socialPosterUrl} alt="" className="absolute inset-0 h-full w-full object-cover" onError={() => setSocialPosterFailed(true)} />}
              <span className="absolute inset-0 bg-gradient-to-b from-black/15 via-black/25 to-black/75" />
              <span className="absolute inset-0 grid place-items-center"><span className="grid h-16 w-16 place-items-center rounded-full bg-white text-black shadow-xl"><Play className="ml-1 h-7 w-7 fill-current" /></span></span>
              <span className="absolute bottom-3 left-3 rounded-full bg-black/75 px-3 py-1.5 text-xs font-bold text-white">{resolvingSocialVideo ? 'Loading TikTok...' : socialVideoError ? 'Try playing here again' : 'Play TikTok here'}</span>
            </button>
            {socialVideoError && <a href={socialVideo.url} target="_blank" rel="noreferrer" className="absolute bottom-3 right-3 z-[1] rounded-full bg-black/75 px-3 py-1.5 text-xs font-bold text-white underline">Open on TikTok instead</a>}
          </>}
        </div> : socialVideo && <a href={socialVideo.url} target="_blank" rel="noreferrer" aria-label={`Open ${socialVideo.provider} video`} className="relative mt-4 block aspect-video overflow-hidden rounded-lg border border-[#263042] bg-gradient-to-br from-[#15171F] via-[#090A0F] to-[#22131C] outline-none focus-visible:ring-2 focus-visible:ring-[#38BDF8]">
          {!socialPosterFailed && <img src={socialPosterUrl} alt="" className="absolute inset-0 h-full w-full object-cover" onError={() => setSocialPosterFailed(true)} />}
          <span className="absolute inset-0 bg-gradient-to-b from-black/15 via-black/25 to-black/75" />
          <span className="absolute inset-0 grid place-items-center"><span className="grid h-16 w-16 place-items-center rounded-full bg-white text-black shadow-xl"><Play className="ml-1 h-7 w-7 fill-current" /></span></span>
          <span className="absolute bottom-3 left-3 rounded-full bg-black/75 px-3 py-1.5 text-xs font-bold text-white">Watch on {socialVideo.provider}</span>
        </a>}

        {imageUrl && <figure className="relative mt-4 overflow-hidden rounded-lg border border-[#263042] bg-[#080E1A]">
          <img src={imageUrl} alt={item.image?.alt_text || ''} width={item.image?.width} height={item.image?.height} className="max-h-[640px] w-full object-contain" />
          <button type="button" onClick={() => setExpanded(true)} className="absolute bottom-2 right-2 inline-flex min-h-10 items-center gap-2 rounded-lg border border-[#263042] bg-[#161C28]/95 px-3 text-xs font-bold text-[#F1F5F9] shadow-lg outline-none hover:bg-[#242D3F] focus-visible:ring-2 focus-visible:ring-[#38BDF8]"><Expand className="h-4 w-4" />Expand</button>
        </figure>}

        <div className="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-[#263042] pt-3">
          {action && issue ? <div className="grid w-full grid-cols-3 gap-2"><Link to={`/issues/${issue.reference_id}`} aria-label={`View ${issue.label || issue.reference_id} agenda`} className="inline-flex min-h-[68px] min-w-0 flex-col items-center justify-center gap-1 rounded-lg bg-[#F5B800] px-2 text-xs font-bold text-[#080E1A] outline-none hover:bg-[#FFCA28] focus-visible:ring-2 focus-visible:ring-[#38BDF8] sm:px-4 sm:text-sm"><span className="inline-flex items-center justify-center gap-2"><Zap className="h-4 w-4 shrink-0 fill-current" /><span>Agenda</span></span><span className="line-clamp-2 w-full text-center text-[10px] font-semibold leading-tight opacity-75 sm:text-[11px]">{issue.label || issue.reference_id}</span></Link><Link to={`/issues/${issue.reference_id}#federal-jobs`} aria-label={`View ${issue.label || issue.reference_id} jobs`} className="inline-flex min-h-[68px] min-w-0 flex-col items-center justify-center gap-1 rounded-lg border border-[#38BDF8]/55 bg-[#0D2538] px-2 text-xs font-bold text-[#7DD3FC] outline-none hover:bg-[#12324a] focus-visible:ring-2 focus-visible:ring-[#38BDF8] sm:px-4 sm:text-sm"><span className="inline-flex items-center justify-center gap-2"><BriefcaseBusiness className="h-4 w-4 shrink-0" /><span>Jobs</span></span><span className="line-clamp-2 w-full text-center text-[10px] font-semibold leading-tight opacity-75 sm:text-[11px]">{issue.label || issue.reference_id}</span></Link><Link to="/forecasts" aria-label={`Forecast ${issue.label || issue.reference_id}`} className="inline-flex min-h-[68px] min-w-0 flex-col items-center justify-center gap-1 rounded-lg border border-[#22C55E]/55 bg-[#102A1A] px-2 text-xs font-bold text-[#86EFAC] outline-none hover:bg-[#173924] focus-visible:ring-2 focus-visible:ring-[#22C55E] sm:px-4 sm:text-sm"><span className="inline-flex items-center justify-center gap-2"><BarChart3 className="h-4 w-4 shrink-0" /><span>Forecast</span></span><span className="line-clamp-2 w-full text-center text-[10px] font-semibold leading-tight opacity-75 sm:text-[11px]">{issue.label || issue.reference_id}</span></Link></div> : action ? <Link to={action.to} className="inline-flex min-h-11 items-center gap-2 rounded-lg bg-[#F5B800] px-4 text-xs font-bold text-[#080E1A] outline-none hover:bg-[#FFCA28] focus-visible:ring-2 focus-visible:ring-[#38BDF8]"><Zap className="h-4 w-4 fill-current" />{action.label}</Link> : <span />}
          <FeedActionBar contentType="post" likeCount={item.reactions?.like || 0} dislikeCount={item.reactions?.disagree || 0} commentCount={item.reply_count} liked={Boolean(liked)} disliked={Boolean(disliked)} saved={item.viewer_bookmarked} likeBusy={busy === 'like'} dislikeBusy={busy === 'disagree'} saveBusy={busy === 'save'} onLike={() => void toggleReaction('like')} onDislike={() => void toggleReaction('disagree')} onComments={onComments} onSave={() => void toggleSave()} shareUrl={shareUrl} shareTitle={item.body.slice(0, 80) || 'Community post'} shareText={item.body} />
        </div>
      </div>
    </article>

    {expanded && imageUrl && <div role="dialog" aria-modal="true" aria-label="Expanded post image" className="fixed inset-0 z-[110] grid place-items-center bg-black/90 p-4" onMouseDown={(event) => { if (event.target === event.currentTarget) setExpanded(false); }}>
      <button type="button" onClick={() => setExpanded(false)} aria-label="Close expanded image" className="absolute right-4 top-4 grid h-11 w-11 place-items-center rounded-full bg-[#161C28] text-white outline-none focus-visible:ring-2 focus-visible:ring-[#38BDF8]"><X className="h-5 w-5" /></button>
      <img src={imageUrl} alt={item.image?.alt_text || ''} className="max-h-[90dvh] max-w-[94vw] object-contain" />
    </div>}
  </>;
}
