import { useState } from 'react';
import { Bookmark, Heart, MessageCircle, Zap } from 'lucide-react';
import { Link } from 'react-router-dom';

import { setDiscussionBookmark, setDiscussionReaction, type PublicDiscussionPost } from '../api/civic';
import { getApiBaseUrl } from '../api/client';
import { useAuth } from '../contexts/AuthContext';
import ShareButton from './ShareButton';

type Props = { item: PublicDiscussionPost; onChange: (next: PublicDiscussionPost) => void; onComments: () => void };

function postedDate(value: string) {
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? 'Date unavailable' : new Intl.DateTimeFormat('en-US', { month: 'short', day: 'numeric', year: 'numeric', timeZone: 'UTC' }).format(parsed);
}

export default function CommunityFeedPost({ item, onChange, onComments }: Props) {
  const { isAuthenticated } = useAuth();
  const [busy, setBusy] = useState('');
  const issue = item.attachments.find((attachment) => attachment.type === 'issue');
  const liked = item.viewer_reactions?.includes('like');
  const shareUrl = `${window.location.origin}/videos?post=${item.id}`;
  const imageUrl = item.image?.url.startsWith('/') ? `${getApiBaseUrl()}${item.image.url}` : item.image?.url;
  const requireLogin = () => { window.location.assign(`/login?next=${encodeURIComponent('/videos')}`); };

  const toggleLike = async () => {
    if (!isAuthenticated) { requireLogin(); return; }
    setBusy('like');
    try {
      const result = await setDiscussionReaction(item.id, 'like', !liked);
      onChange({ ...item, reactions: result.reactions, viewer_reactions: result.enabled ? [...item.viewer_reactions.filter((value) => value !== 'like'), 'like'] : item.viewer_reactions.filter((value) => value !== 'like') });
    } finally { setBusy(''); }
  };
  const toggleSave = async () => {
    if (!isAuthenticated) { requireLogin(); return; }
    setBusy('save');
    try { const result = await setDiscussionBookmark(item.id, !item.viewer_bookmarked); onChange({ ...item, viewer_bookmarked: result.bookmarked }); }
    finally { setBusy(''); }
  };

  const actions = <div className="mt-7 flex flex-wrap items-center gap-2">
    <button type="button" disabled={busy === 'like'} onClick={() => void toggleLike()} aria-label={`${liked ? 'Unlike' : 'Like'} post`} className="inline-flex min-h-11 items-center gap-2 rounded-xl border border-white/15 bg-white/[.06] px-4 font-bold hover:bg-white/10"><Heart className={`h-5 w-5 ${liked ? 'fill-rose-500 text-rose-500' : ''}`} />{item.reactions?.like || 0}</button>
    <button type="button" onClick={onComments} className="inline-flex min-h-11 items-center gap-2 rounded-xl border border-white/15 bg-white/[.06] px-4 font-bold hover:bg-white/10"><MessageCircle className="h-5 w-5" />Comments {item.reply_count}</button>
    <button type="button" disabled={busy === 'save'} onClick={() => void toggleSave()} className="inline-flex min-h-11 items-center gap-2 rounded-xl border border-white/15 bg-white/[.06] px-4 font-bold hover:bg-white/10"><Bookmark className={`h-5 w-5 ${item.viewer_bookmarked ? 'fill-white' : ''}`} />Save</button>
    <ShareButton ariaLabel="Share this post" url={shareUrl} title={item.body.slice(0, 80)} text={item.body} />
  </div>;

  const context = <>
    <div className="flex items-center gap-3"><div aria-hidden="true" className="grid h-11 w-11 place-content-center rounded-full bg-amber-300 font-black text-slate-950">{item.author.display_name.slice(0, 1).toUpperCase()}</div><div><p className="font-bold">{item.author.display_name}</p><p className="text-xs text-slate-400">Community post - {postedDate(item.created_at)}</p></div></div>
    {issue && <Link to={`/issues/${issue.reference_id}`} className="mt-6 inline-flex text-xs font-black uppercase tracking-[0.2em] text-amber-300 hover:text-amber-200">Issue - {issue.label || issue.reference_id}</Link>}
    <p className="mt-4 whitespace-pre-wrap text-2xl font-semibold leading-relaxed sm:text-3xl">{item.body}</p>
    {issue && <div className="mt-7 flex flex-wrap gap-3"><Link to={`/issues/${issue.reference_id}`} className="inline-flex min-h-12 items-center rounded-xl border border-white/20 bg-white/10 px-5 font-bold">View Agenda</Link><Link to={`/issues/${issue.reference_id}#legislation`} className="inline-flex min-h-12 items-center gap-2 rounded-xl bg-amber-300 px-5 font-black text-slate-950"><Zap className="h-5 w-5 fill-current" />ACT: Bills</Link></div>}
    {actions}
  </>;

  if (imageUrl) return <article data-feed-post-id={item.id} className="min-h-screen snap-start border-b border-white/10 bg-[#070b14] text-white">
    <div className="mx-auto grid min-h-screen max-w-7xl items-center gap-6 px-4 pb-12 pt-24 lg:grid-cols-[minmax(320px,0.9fr)_minmax(340px,1fr)] lg:px-8">
      <figure className="overflow-hidden rounded-3xl border border-white/15 bg-black shadow-2xl shadow-black/40"><img src={imageUrl} alt={item.image?.alt_text || ''} width={item.image?.width} height={item.image?.height} className="max-h-[72vh] w-full object-contain" /></figure>
      <div>{context}</div>
    </div>
  </article>;

  return <article data-feed-post-id={item.id} className="min-h-screen snap-start border-b border-white/10 bg-[#0b1220] text-white">
    <div className="mx-auto flex min-h-screen max-w-4xl flex-col justify-center px-6 pb-16 pt-28 sm:px-10">
      <div className="rounded-3xl border border-white/15 bg-white/[.04] p-6 shadow-2xl shadow-black/25 sm:p-10">{context}</div>
    </div>
  </article>;
}

