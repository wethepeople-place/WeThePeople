import { useEffect, useState, type FormEvent } from 'react';
import { ChevronDown, ChevronUp, Heart, MessageCircle, Send, ThumbsDown, X } from 'lucide-react';
import { Link } from 'react-router-dom';

import {
  createDiscussionReply,
  createVideoComment,
  fetchPublicDiscussion,
  fetchVideoComments,
  setDiscussionReaction,
  type DiscussionReaction,
  type PublicDiscussionDetail,
  type PublicDiscussionPost,
} from '../api/civic';
import { useAuth } from '../contexts/AuthContext';

type Props = {
  videoId: string;
  videoCaption: string;
  open: boolean;
  onClose: () => void;
  embedded?: boolean;
};

function ReplyThread({ post, videoId }: { post: PublicDiscussionPost; videoId: string }) {
  const { isAuthenticated } = useAuth();
  const [expanded, setExpanded] = useState(false);
  const [detail, setDetail] = useState<PublicDiscussionDetail | null>(null);
  const [body, setBody] = useState('');
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [reactions, setReactions] = useState(post.reactions || { like: 0, insightful: 0, disagree: 0 });
  const [viewerReactions, setViewerReactions] = useState<DiscussionReaction[]>(post.viewer_reactions || []);
  const [reactionBusy, setReactionBusy] = useState('');
  const loginUrl = `/login?next=${encodeURIComponent(`/videos/${videoId}?comments=1`)}`;

  const toggleReaction = async (reaction: DiscussionReaction) => {
    const enabled = !viewerReactions.includes(reaction);
    setReactionBusy(reaction); setError('');
    try {
      const result = await setDiscussionReaction(post.id, reaction, enabled);
      setReactions(result.reactions);
      setViewerReactions((current) => enabled ? [...current, reaction] : current.filter((value) => value !== reaction));
    } catch (reason) { setError(reason instanceof Error ? reason.message : 'Reaction could not be saved.'); }
    finally { setReactionBusy(''); }
  };

  const toggle = async () => {
    if (expanded) { setExpanded(false); return; }
    setExpanded(true);
    if (detail || post.reply_count === 0) return;
    try { setDetail(await fetchPublicDiscussion(post.id)); }
    catch (reason) { setError(reason instanceof Error ? reason.message : 'Replies could not load.'); }
  };

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setSubmitting(true); setError('');
    try {
      await createDiscussionReply(post.id, body);
      setBody('');
      try { setDetail(await fetchPublicDiscussion(post.id)); }
      catch { /* The reply was saved; the next panel refresh will load it. */ }
    } catch (reason) { setError(reason instanceof Error ? reason.message : 'Reply could not be posted.'); }
    finally { setSubmitting(false); }
  };

  return <article className="border-b border-white/10 px-5 py-5">
    <div className="flex gap-3">
      <div aria-hidden="true" className="grid h-9 w-9 shrink-0 place-content-center rounded-full bg-amber-300 font-bold text-slate-950">{post.author.display_name.slice(0, 1).toUpperCase()}</div>
      <div className="min-w-0 flex-1">
        <p className="font-semibold text-white">{post.author.display_name}{post.author.is_demo && <span className="ml-2 rounded-full border border-amber-300/50 px-2 py-0.5 text-[10px] uppercase tracking-wide text-amber-200">Demo data</span>}</p>
        <p className="mt-1 whitespace-pre-wrap leading-6 text-slate-200">{post.body}</p>
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <button type="button" className="inline-flex min-h-11 items-center gap-2 rounded-full px-2 text-sm font-semibold text-slate-300 outline-none hover:text-white focus-visible:ring-4 focus-visible:ring-amber-300/70" aria-expanded={expanded} onClick={() => void toggle()}>
            {expanded ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}
            {post.reply_count ? `${post.reply_count} ${post.reply_count === 1 ? 'reply' : 'replies'}` : 'Reply'}
          </button>
          {isAuthenticated ? <button type="button" disabled={Boolean(reactionBusy)} aria-pressed={viewerReactions.includes('like')} onClick={() => void toggleReaction('like')} className={`inline-flex min-h-11 items-center gap-1.5 rounded-full px-2 text-sm ${viewerReactions.includes('like') ? 'text-amber-300' : 'text-slate-300'}`} aria-label={`Like comment, ${reactions.like || 0}`}><Heart className={`h-4 w-4 ${viewerReactions.includes('like') ? 'fill-current' : ''}`} />{reactions.like || 0}</button> : <Link to={loginUrl} className="inline-flex min-h-11 items-center gap-1.5 px-2 text-sm text-slate-300" aria-label="Sign in to like comment"><Heart className="h-4 w-4" />{reactions.like || 0}</Link>}
          {isAuthenticated ? <button type="button" disabled={Boolean(reactionBusy)} aria-pressed={viewerReactions.includes('disagree')} onClick={() => void toggleReaction('disagree')} className={`inline-flex min-h-11 items-center gap-1.5 rounded-full px-2 text-sm ${viewerReactions.includes('disagree') ? 'text-amber-300' : 'text-slate-300'}`} aria-label={`Disagree with comment, ${reactions.disagree || 0}`}><ThumbsDown className="h-4 w-4" />{reactions.disagree || 0}</button> : <Link to={loginUrl} className="inline-flex min-h-11 items-center gap-1.5 px-2 text-sm text-slate-300" aria-label="Sign in to disagree with comment"><ThumbsDown className="h-4 w-4" />{reactions.disagree || 0}</Link>}
        </div>
      </div>
    </div>
    {expanded && <div className="ml-12 mt-3 space-y-3">
      {detail?.replies.map((reply) => <div key={reply.id} className="rounded-2xl bg-white/5 px-4 py-3"><p className="text-sm font-semibold text-white">{reply.author.display_name}</p><p className="mt-1 whitespace-pre-wrap text-sm leading-6 text-slate-200">{reply.body}</p></div>)}
      {post.reply_count > 0 && !detail && !error && <p className="text-sm text-slate-400">Loading replies…</p>}
      {isAuthenticated ? <form className="flex items-end gap-2" onSubmit={submit}>
        <label className="sr-only" htmlFor={`reply-${post.id}`}>Reply to {post.author.display_name}</label>
        <textarea id={`reply-${post.id}`} required maxLength={10000} rows={2} value={body} onChange={(event) => setBody(event.target.value)} className="min-h-12 flex-1 resize-none rounded-2xl border border-white/15 bg-black/30 px-4 py-3 text-sm text-white outline-none placeholder:text-slate-500 focus-visible:ring-4 focus-visible:ring-amber-300/70" placeholder="Write a reply…" />
        <button disabled={submitting} className="grid min-h-12 min-w-12 place-content-center rounded-full bg-amber-300 text-slate-950 outline-none focus-visible:ring-4 focus-visible:ring-white/70 disabled:opacity-60" aria-label="Post reply"><Send className="h-5 w-5" /></button>
      </form> : <Link className="inline-block py-2 text-sm font-semibold text-amber-300 underline" to={`/login?next=${encodeURIComponent(`/discuss/${post.id}`)}`}>Sign in to reply</Link>}
      {error && <p role="alert" className="text-sm text-rose-300">{error}</p>}
    </div>}
  </article>;
}

export default function VideoCommentsPanel({ videoId, videoCaption, open, onClose, embedded = false }: Props) {
  const { isAuthenticated } = useAuth();
  const [items, setItems] = useState<PublicDiscussionPost[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');
  const [body, setBody] = useState('');
  const [submitting, setSubmitting] = useState(false);

  const load = async () => {
    setLoading(true); setError('');
    try { setItems((await fetchVideoComments(videoId)).items); }
    catch (reason) { setError(reason instanceof Error ? reason.message : 'Comments could not load.'); }
    finally { setLoading(false); }
  };

  useEffect(() => { if (open) void load(); }, [open, videoId]);
  useEffect(() => {
    if (!open || embedded) return;
    const onKey = (event: KeyboardEvent) => { if (event.key === 'Escape') onClose(); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [embedded, open, onClose]);

  const submit = async (event: FormEvent) => {
    event.preventDefault(); setSubmitting(true); setError(''); setSuccess('');
    try {
      const result = await createVideoComment(videoId, body.trim());
      setBody('');
      setSuccess(result.message || 'Comment submitted for moderation.');
    } catch (reason) { setError(reason instanceof Error ? reason.message : 'Comment could not be submitted.'); }
    finally { setSubmitting(false); }
  };

  if (!open) return null;
  const panel = <aside aria-label={`Comments for ${videoCaption}`} aria-modal={embedded ? undefined : 'true'} role={embedded ? undefined : 'dialog'} className={`flex w-full flex-col overflow-hidden border-l border-white/10 bg-[#090d16] text-white ${embedded ? 'h-full' : 'h-[86vh] rounded-t-3xl shadow-2xl md:h-full md:max-w-md md:rounded-none'}`}>
      <header className={`flex items-center justify-between border-b border-white/10 px-5 py-4 ${embedded ? 'pr-20' : ''}`}>
        <div className="min-w-0 flex-1"><h2 className="text-xl font-bold">Comments <span className="text-slate-400">{items.reduce((sum, item) => sum + 1 + item.reply_count, 0)}</span></h2><p className="mt-1 line-clamp-1 text-xs text-slate-400">{videoCaption}</p></div>
        {!embedded && <button autoFocus type="button" onClick={onClose} className="grid min-h-11 min-w-11 place-content-center rounded-full bg-white/10 outline-none hover:bg-white/15 focus-visible:ring-4 focus-visible:ring-amber-300/70" aria-label="Close comments"><X className="h-5 w-5" /></button>}
      </header>
      <div className="flex-1 overflow-y-auto overscroll-contain">
        {loading && <p className="p-6 text-slate-400">Loading comments…</p>}
        {error && <p role="alert" className="m-5 rounded-2xl border border-rose-400/30 bg-rose-400/10 p-4 text-rose-200">{error}</p>}
        {!loading && !error && items.length === 0 && <div className="grid min-h-64 place-content-center px-8 text-center"><MessageCircle className="mx-auto h-9 w-9 text-slate-500" /><h3 className="mt-4 text-lg font-semibold">No published comments yet</h3><p className="mt-2 text-sm leading-6 text-slate-400">Start a sourced, civil conversation. Nothing is posted automatically.</p></div>}
        {!loading && items.map((post) => <ReplyThread key={post.id} post={post} videoId={videoId} />)}
      </div>
      <footer className="border-t border-white/10 bg-[#090d16] px-4 pb-[max(1rem,env(safe-area-inset-bottom))] pt-4">
        {success && <p role="status" className="mb-3 rounded-2xl border border-emerald-300/30 bg-emerald-300/10 px-4 py-3 text-sm font-semibold text-emerald-200">{success}. Your comment was received and is awaiting review.</p>}
        {isAuthenticated ? <form onSubmit={submit} className="flex items-end gap-2">
          <label className="sr-only" htmlFor={`video-comment-${videoId}`}>Add a comment</label>
          <textarea id={`video-comment-${videoId}`} required maxLength={10000} rows={2} value={body} onChange={(event) => { setBody(event.target.value); setSuccess(''); }} className="min-h-12 flex-1 resize-none rounded-2xl border border-white/15 bg-white/5 px-4 py-3 text-white outline-none placeholder:text-slate-500 focus-visible:ring-4 focus-visible:ring-amber-300/70" placeholder="Add a comment…" />
          <button disabled={submitting || !body.trim()} className="grid min-h-12 min-w-12 place-content-center rounded-full bg-amber-300 text-slate-950 outline-none focus-visible:ring-4 focus-visible:ring-white/70 disabled:opacity-60" aria-label={submitting ? 'Submitting comment' : 'Submit comment for review'}><Send className="h-5 w-5" /></button>
        </form> : <Link className="block rounded-full bg-amber-300 px-5 py-3 text-center font-bold text-slate-950 outline-none focus-visible:ring-4 focus-visible:ring-white/70" to={`/login?next=${encodeURIComponent(`/videos/${videoId}?comments=1`)}`}>Sign in to comment</Link>}
      </footer>
    </aside>;
  if (embedded) return panel;
  return <div className="fixed inset-0 z-[80] flex items-end justify-end bg-black/70 md:items-stretch" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>{panel}</div>;
}
