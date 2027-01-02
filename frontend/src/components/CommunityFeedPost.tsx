import { BriefcaseBusiness, Expand, ExternalLink, Mail, Play, Vote, X, Zap } from 'lucide-react';
import { useState } from 'react';
import { Link } from 'react-router-dom';

import { setDiscussionBookmark, setDiscussionReaction, type PublicDiscussionPost } from '../api/civic';
import { getApiBaseUrl } from '../api/client';
import { useAuth } from '../contexts/AuthContext';
import { newMessagePath } from '../api/messages';
import FeedActionBar from './FeedActionBar';
import FeedCommentPreview from './FeedCommentPreview';
import FeedTopicPicker, { type FeedTopic } from './FeedTopicPicker';
import PostOptionsMenu from './PostOptionsMenu';
import UserFollowButton from './UserFollowButton';
import DiscussionVideoEmbed from './DiscussionVideoEmbed';
import NativeCreatorVideo from './NativeCreatorVideo';
import RedditPostCard, { redditPostLink } from './RedditPostCard';
import XPostEmbed, { getXStatusId } from './XPostEmbed';
import { actPetitionSearchPath } from '../lib/petitionSearch';

type Props = {
  item: PublicDiscussionPost;
  topics: FeedTopic[];
  activeNativeVideo?: boolean;
  reducedMotion?: boolean;
  onNativeVideoActive?: () => void;
  onChange: (next: PublicDiscussionPost) => void;
  onDeleted: () => void;
  onComments: () => void;
  onAddAgenda?: () => void;
};

function postedDate(value: string) {
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? 'Date unavailable' : new Intl.DateTimeFormat('en-US', { month: 'short', day: 'numeric', year: 'numeric', timeZone: 'UTC' }).format(parsed);
}

function xPostLink(body: string) {
  const candidate = body.match(/https:\/\/(?:www\.)?(?:x\.com|twitter\.com)\/[A-Za-z0-9_]+\/status\/[0-9]+(?:\?[^\s]*)?/i)?.[0] || '';
  return getXStatusId(candidate) ? candidate : '';
}

type SocialVideoPreview = {
  url: string;
  provider: 'TikTok' | 'YouTube';
  posterPath: 'tiktok' | 'youtube';
  kind: 'post' | 'video';
};

function isTikTokPhotoPost(url: string) {
  try {
    const parts = new URL(url).pathname.split('/').filter(Boolean);
    return parts.length === 3 && parts[1] === 'photo';
  } catch { return false; }
}

function socialVideoFrom(item: PublicDiscussionPost): SocialVideoPreview | null {
  if (item.video_link?.provider === 'tiktok') {
    const url = item.video_link.canonical_url;
    return { url, provider: 'TikTok', posterPath: 'tiktok', kind: isTikTokPhotoPost(url) ? 'post' : 'video' };
  }
  if (item.video_link?.provider === 'youtube') {
    return { url: item.video_link.canonical_url, provider: 'YouTube', posterPath: 'youtube', kind: 'video' };
  }
  const tiktok = item.body.match(/https:\/\/(?:www\.|m\.|vm\.|vt\.)?tiktok\.com\/[^\s<]+/i)?.[0];
  if (tiktok) {
    const url = tiktok.replace(/[),.;!?]+$/, '');
    return { url, provider: 'TikTok', posterPath: 'tiktok', kind: isTikTokPhotoPost(url) ? 'post' : 'video' };
  }
  const youtube = item.body.match(/https:\/\/(?:(?:www\.|m\.)?youtube\.com\/(?:watch\?[^\s<]+|shorts\/[^\s<]+|embed\/[^\s<]+)|youtu\.be\/[^\s<]+)/i)?.[0];
  return youtube ? { url: youtube.replace(/[),.;!?]+$/, ''), provider: 'YouTube', posterPath: 'youtube', kind: 'video' } : null;
}

export default function CommunityFeedPost({
  item,
  topics,
  activeNativeVideo = false,
  reducedMotion = false,
  onNativeVideoActive,
  onChange,
  onDeleted,
  onComments,
  onAddAgenda,
}: Props) {
  const { isAuthenticated, user } = useAuth();
  const [busy, setBusy] = useState('');
  const [expanded, setExpanded] = useState(false);
  const [socialPosterFailed, setSocialPosterFailed] = useState(false);
  const issue = item.attachments.find((attachment) => attachment.type === 'issue');
  const bill = item.attachments.find((attachment) => attachment.type === 'bill');
  const liked = item.viewer_reactions?.includes('like');
  const disliked = item.viewer_reactions?.includes('disagree');
  const sharePath = import.meta.env.VITE_SITE_IDENTITY === 'politicsgram' ? `/discuss/${item.id}` : `/videos?post=${item.id}`;
  const shareUrl = window.location.origin + sharePath;
  const imageUrl = item.image?.url.startsWith('/') ? `${getApiBaseUrl()}${item.image.url}` : item.image?.url;
  const socialVideo = socialVideoFrom(item);
  const redditUrl = redditPostLink(item.body);
  const xPostUrl = redditUrl ? '' : xPostLink(item.body);
  const visibleBody = redditUrl ? item.body.replace(redditUrl, '').trim() : xPostUrl ? item.body.replace(xPostUrl, '').trim() : socialVideo && item.body.trim() === socialVideo.url ? '' : item.body;
  const socialPosterUrl = socialVideo ? `${getApiBaseUrl()}/videos/${socialVideo.posterPath}/poster?url=${encodeURIComponent(socialVideo.url)}` : '';
  const requireLogin = () => { window.location.assign(`/login?next=${encodeURIComponent('/videos')}`); };
  const authorProfileUrl = item.author.id && !item.author.is_demo
    ? item.author.id === user?.id ? '/account' : `/members/${item.author.id}`
    : null;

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
    <article data-feed-post-id={item.id} className="feed-theme-card w-full min-w-0 max-w-full scroll-mt-28 overflow-hidden rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] text-[var(--color-text-1)] shadow-[0_16px_40px_rgba(0,0,0,.10)]">
      <div className="p-4 sm:p-5">
        <div className="flex items-start justify-between gap-3">
          {issue ? <FeedTopicPicker currentTopic={{ slug: issue.reference_id, title: issue.label || issue.reference_id }} topics={topics} onAddAgenda={onAddAgenda} /> : <span />}
          <PostOptionsMenu
            postId={item.id}
            body={item.body}
            currentTopic={issue ? { slug: issue.reference_id, title: issue.label || issue.reference_id } : null}
            topics={topics}
            shareUrl={shareUrl}
            isOwner={Boolean(item.viewer_is_author)}
            hasMedia={Boolean(item.image || item.video_link || item.native_video)}
            onChanged={(updated) => onChange(updated)}
            onDeleted={onDeleted}
          />
        </div>

        <div className="mt-2 sm:flex sm:items-center sm:gap-2">
          <div className="flex min-w-0 items-center gap-2">
            {authorProfileUrl ? <Link to={authorProfileUrl} aria-label={`View ${item.author.display_name}'s profile`} className="grid h-9 w-9 shrink-0 place-content-center rounded-full bg-[#F5B800] text-sm font-bold text-[#080E1A] outline-none hover:ring-2 hover:ring-[#F5B800]/40 focus-visible:ring-2 focus-visible:ring-[#38BDF8]">{item.author.display_name.slice(0, 1).toUpperCase()}</Link> : <div aria-hidden="true" className="grid h-9 w-9 shrink-0 place-content-center rounded-full bg-[#F5B800] text-sm font-bold text-[#080E1A]">{item.author.display_name.slice(0, 1).toUpperCase()}</div>}
            <div className="min-w-0 flex-1">{authorProfileUrl ? <Link to={`/?author=${item.author.id}&name=${encodeURIComponent(item.author.display_name)}`} className="block truncate text-sm font-bold hover:text-[#F5B800] hover:underline">{item.author.display_name}</Link> : <p className="truncate text-sm font-bold">{item.author.display_name}</p>}<p className="text-[11px] text-[#94A3B8]">Community post - {postedDate(item.created_at)}</p></div>
          </div>
          {item.author.id && item.author.id !== user?.id && !item.author.is_demo && <div className="ml-11 mt-2 grid grid-cols-2 items-center gap-2 sm:ml-auto sm:mt-0 sm:flex sm:w-auto sm:flex-nowrap [&>span>button]:w-full">
            <UserFollowButton userId={item.author.id} displayName={item.author.display_name} />
            {isAuthenticated && <Link to={newMessagePath(item.author.id, item.author.display_name)} className="inline-flex min-h-10 w-full shrink-0 items-center justify-center gap-1.5 rounded-full border border-[#475569] px-2.5 text-[11px] font-bold text-[#DDE2F4] outline-none hover:border-[#F5B800] hover:text-[#F5B800] focus-visible:ring-2 focus-visible:ring-[#38BDF8] sm:w-auto" aria-label={`Message ${item.author.display_name}`}><Mail className="h-4 w-4" /><span>Message</span></Link>}
          </div>}
        </div>

        {visibleBody && <p className="mt-4 whitespace-pre-wrap text-[15px] leading-6 text-[var(--color-text-1)] sm:text-base">{visibleBody}</p>}
        {redditUrl && <RedditPostCard url={redditUrl} postId={item.id} />}
        {xPostUrl && <XPostEmbed canonicalUrl={xPostUrl} title={`X post shared by ${item.author.display_name}`} />}

        {socialVideo?.kind === 'post' && item.video_link?.provider === 'tiktok'
          ? <DiscussionVideoEmbed video={item.video_link} title={`TikTok photo post shared by ${item.author.display_name}`} postId={item.id} />
          : socialVideo?.kind === 'video' && item.video_link
            ? <Link data-feed-scroll-anchor to={`/watch/community-${item.id}`} aria-label={`Play ${socialVideo.provider} video on WeThePeople`} className="relative mt-4 block aspect-video overflow-hidden rounded-lg border border-[#263042] bg-gradient-to-br from-[#15171F] via-[#090A0F] to-[#22131C] outline-none [contain:layout_paint] [overflow-anchor:none] focus-visible:ring-2 focus-visible:ring-[#38BDF8]">
              {!socialPosterFailed && <img src={socialPosterUrl} alt="" className="absolute inset-0 h-full w-full object-cover" onError={() => setSocialPosterFailed(true)} />}
              <span className="absolute inset-0 bg-gradient-to-b from-black/15 via-black/25 to-black/75" />
              <span className="absolute inset-0 grid place-items-center"><span className="grid h-16 w-16 place-items-center rounded-full bg-white text-black shadow-xl"><Play className="ml-1 h-7 w-7 fill-current" /></span></span>
              <span className="absolute bottom-3 left-3 rounded-full bg-black/75 px-3 py-1.5 text-xs font-bold text-white">Watch on WeThePeople</span>
            </Link>
          : socialVideo && <a data-feed-scroll-anchor href={socialVideo.url} target="_blank" rel="noreferrer" aria-label={`Open ${socialVideo.provider} ${socialVideo.kind}`} className="relative mt-4 block aspect-video overflow-hidden rounded-lg border border-[#263042] bg-gradient-to-br from-[#15171F] via-[#090A0F] to-[#22131C] outline-none [contain:layout_paint] [overflow-anchor:none] focus-visible:ring-2 focus-visible:ring-[#38BDF8]">
          {!socialPosterFailed && <img src={socialPosterUrl} alt="" className="absolute inset-0 h-full w-full object-cover" onError={() => setSocialPosterFailed(true)} />}
          <span className="absolute inset-0 bg-gradient-to-b from-black/15 via-black/25 to-black/75" />
          <span className="absolute inset-0 grid place-items-center"><span className="grid h-16 w-16 place-items-center rounded-full bg-white text-black shadow-xl">{socialVideo.kind === 'post' ? <ExternalLink className="h-7 w-7" /> : <Play className="ml-1 h-7 w-7 fill-current" />}</span></span>
          <span className="absolute bottom-3 left-3 rounded-full bg-black/75 px-3 py-1.5 text-xs font-bold text-white">{socialVideo.kind === 'post' ? 'Open' : 'Watch'} on {socialVideo.provider}</span>
        </a>}

        {item.native_video && <NativeCreatorVideo video={item.native_video} title={`Creator video shared by ${item.author.display_name}`} active={activeNativeVideo} reducedMotion={reducedMotion} onActive={onNativeVideoActive} />}

        {imageUrl && <figure data-feed-scroll-anchor className="relative mt-4 overflow-hidden rounded-lg border border-[#263042] bg-[#080E1A] [overflow-anchor:none]">
          <img src={imageUrl} alt={item.image?.alt_text || ''} width={item.image?.width} height={item.image?.height} className="max-h-[640px] w-full object-contain" />
          <button type="button" onClick={() => setExpanded(true)} className="absolute bottom-2 right-2 inline-flex min-h-10 items-center gap-2 rounded-lg border border-[#263042] bg-[#161C28]/95 px-3 text-xs font-bold text-[#F1F5F9] shadow-lg outline-none hover:bg-[#242D3F] focus-visible:ring-2 focus-visible:ring-[#38BDF8]"><Expand className="h-4 w-4" />Expand</button>
        </figure>}

        <div className="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-[#263042] pt-3">
          {action && issue ? <div className="grid w-full grid-cols-3 gap-2"><Link to={`/issues/${issue.reference_id}`} aria-label={`View ${issue.label || issue.reference_id} agenda`} className="feed-topic-action inline-flex min-h-12 min-w-0 items-center justify-center gap-1.5 rounded-lg border border-white/10 bg-white/[0.03] px-2 text-xs font-bold text-slate-200 outline-none transition hover:border-white/20 hover:bg-white/[0.07] focus-visible:ring-2 focus-visible:ring-white/50 sm:min-h-16 sm:flex-col sm:gap-1 sm:px-4 sm:text-sm"><span className="inline-flex items-center justify-center gap-1.5"><Zap className="h-4 w-4 shrink-0 fill-current" /><span>Agenda</span></span><span className="hidden w-full text-center text-[11px] font-semibold leading-tight text-slate-400 sm:line-clamp-1">{issue.label || issue.reference_id}</span></Link><Link to={`/issues/${issue.reference_id}#federal-jobs`} aria-label={`View ${issue.label || issue.reference_id} jobs`} className="feed-topic-action inline-flex min-h-12 min-w-0 items-center justify-center gap-1.5 rounded-lg border border-white/10 bg-white/[0.03] px-2 text-xs font-bold text-slate-200 outline-none transition hover:border-white/20 hover:bg-white/[0.07] focus-visible:ring-2 focus-visible:ring-white/50 sm:min-h-16 sm:flex-col sm:gap-1 sm:px-4 sm:text-sm"><span className="inline-flex items-center justify-center gap-1.5"><BriefcaseBusiness className="h-4 w-4 shrink-0" /><span>Jobs</span></span><span className="hidden w-full text-center text-[11px] font-semibold leading-tight text-slate-400 sm:line-clamp-1">{issue.label || issue.reference_id}</span></Link><Link to={actPetitionSearchPath(issue.reference_id, issue.label)} aria-label={`Search ${issue.label || issue.reference_id} petitions`} className="group inline-flex min-h-12 min-w-0 items-center justify-center gap-1.5 rounded-lg border border-[#F5B800]/45 bg-[#F5B800]/[0.04] px-2 text-xs font-bold text-[#F8C21A] outline-none transition hover:border-[#F5B800] hover:bg-[#F5B800] hover:text-[#080E1A] focus-visible:ring-2 focus-visible:ring-[#38BDF8] active:bg-[#F5B800] active:text-[#080E1A] sm:min-h-16 sm:flex-col sm:gap-1 sm:px-4 sm:text-sm"><span className="inline-flex items-center justify-center gap-1.5"><Vote className="h-4 w-4 shrink-0" /><span>ACT</span></span><span className="hidden w-full text-center text-[11px] font-semibold leading-tight text-[#F8C21A]/70 group-hover:text-[#080E1A]/70 group-active:text-[#080E1A]/70 sm:line-clamp-1">{issue.label || issue.reference_id}</span></Link></div> : action ? <Link to={action.to} className="inline-flex min-h-11 items-center gap-2 rounded-lg bg-[#F5B800] px-4 text-xs font-bold text-[#080E1A] outline-none hover:bg-[#FFCA28] focus-visible:ring-2 focus-visible:ring-[#38BDF8]"><Zap className="h-4 w-4 fill-current" />{action.label}</Link> : <span />}
          <FeedActionBar contentType="post" likeCount={item.reactions?.like || 0} dislikeCount={item.reactions?.disagree || 0} commentCount={item.reply_count} liked={Boolean(liked)} disliked={Boolean(disliked)} saved={item.viewer_bookmarked} likeBusy={busy === 'like'} dislikeBusy={busy === 'disagree'} saveBusy={busy === 'save'} onLike={() => void toggleReaction('like')} onDislike={() => void toggleReaction('disagree')} onComments={onComments} onSave={() => void toggleSave()} shareUrl={shareUrl} shareTitle={item.body.slice(0, 80) || 'Community post'} shareText={item.body} />
        </div>

        <FeedCommentPreview kind="post" id={item.id} count={item.reply_count} onComments={onComments} />
      </div>
    </article>

    {expanded && imageUrl && <div role="dialog" aria-modal="true" aria-label="Expanded post image" className="fixed inset-0 z-[110] grid place-items-center bg-black/90 p-4" onMouseDown={(event) => { if (event.target === event.currentTarget) setExpanded(false); }}>
      <button type="button" onClick={() => setExpanded(false)} aria-label="Close expanded image" className="absolute right-4 top-4 grid h-11 w-11 place-items-center rounded-full bg-[#161C28] text-white outline-none focus-visible:ring-2 focus-visible:ring-[#38BDF8]"><X className="h-5 w-5" /></button>
      <img src={imageUrl} alt={item.image?.alt_text || ''} className="max-h-[90dvh] max-w-[94vw] object-contain" />
    </div>}
  </>;
}




