import { MessageCircle, Send, X } from 'lucide-react';
import { useEffect, useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';

import { createGovernmentFeedComment, fetchGovernmentFeedComments, setGovernmentFeedCommentBookmark, setGovernmentFeedCommentReaction, type GovernmentFeedComment, type GovernmentFeedEvent } from '../api/governmentFeed';
import { createDiscussion } from '../api/civic';
import { useAuth } from '../contexts/AuthContext';
import CommentActionBar from './CommentActionBar';

type Props = { item: GovernmentFeedEvent; open: boolean; onClose: () => void; onComment: (count: number) => void };

function OfficialCommentItem({ comment, eventId }: { comment: GovernmentFeedComment; eventId: string }) {
  const { authedFetch } = useAuth();
  const [current, setCurrent] = useState(comment);
  const shareUrl = `${window.location.origin}/?official=${encodeURIComponent(eventId)}&comment=${comment.id}`;

  useEffect(() => setCurrent(comment), [comment]);

  const repost = async () => {
    const quote = current.body.length > 9000 ? `${current.body.slice(0, 9000)}...` : current.body;
    await createDiscussion({ body: `Reposted a comment from ${current.author.display_name}:\n\n"${quote}"\n\n${shareUrl}` });
  };

  return <article className="border-b border-[var(--color-border)] px-4 py-3.5">
    <div className="flex gap-3">
      <div aria-hidden="true" className="grid h-9 w-9 shrink-0 place-content-center rounded-full bg-white/10 font-bold">{current.author.display_name.slice(0, 1).toUpperCase()}</div>
      <div className="min-w-0 flex-1">
        <p className="font-semibold text-[var(--color-accent-text)]">{current.author.display_name}</p>
        <p className="mt-0.5 whitespace-pre-wrap leading-5 text-[var(--color-text-1)]">{current.body}</p>
        <CommentActionBar
          authorName={current.author.display_name}
          body={current.body}
          shareUrl={shareUrl}
          loveCount={current.reactions?.like || 0}
          dislikeCount={current.reactions?.disagree || 0}
          loved={current.viewer_reactions?.includes('like') || false}
          disliked={current.viewer_reactions?.includes('disagree') || false}
          saved={Boolean(current.viewer_bookmarked)}
          onLove={async (active) => setCurrent(await setGovernmentFeedCommentReaction(authedFetch, current.id, 'like', active))}
          onDislike={async (active) => setCurrent(await setGovernmentFeedCommentReaction(authedFetch, current.id, 'disagree', active))}
          onSave={async (active) => setCurrent(await setGovernmentFeedCommentBookmark(authedFetch, current.id, active))}
          onRepost={repost}
        />
      </div>
    </div>
  </article>;
}

export default function OfficialCommentsPanel({ item, open, onClose, onComment }: Props) {
  const { authedFetch, isAuthenticated } = useAuth();
  const [comments, setComments] = useState<GovernmentFeedComment[]>([]);
  const [body, setBody] = useState('');
  const [loading, setLoading] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');

  const load = async (showSpinner = true) => {
    if (showSpinner) setLoading(true);
    setError('');
    try {
      const next = await fetchGovernmentFeedComments(item.id);
      setComments(next);
      onComment(next.length);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Comments could not load.');
    } finally {
      if (showSpinner) setLoading(false);
    }
  };

  useEffect(() => {
    if (!open) return;
    void load();
    const interval = window.setInterval(() => void load(false), 5000);
    return () => window.clearInterval(interval);
  }, [item.id, open]);
  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => { if (event.key === 'Escape') onClose(); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose, open]);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!body.trim()) return;
    setSubmitting(true); setError('');
    try {
      const created = await createGovernmentFeedComment(authedFetch, item.id, body.trim());
      const next = [...comments, created];
      setComments(next); setBody(''); onComment(next.length);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Comment could not be posted.');
    } finally { setSubmitting(false); }
  };

  if (!open) return null;
  return <div className="fixed inset-0 z-[90] flex items-end justify-end bg-black/70 md:items-stretch" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>
    <aside aria-label={`Comments for ${item.headline}`} aria-modal="true" role="dialog" className="flex h-[86vh] w-full flex-col overflow-hidden rounded-t-3xl border-l border-[var(--color-border)] bg-[var(--color-surface)] text-[var(--color-text-1)] shadow-2xl md:h-full md:max-w-md md:rounded-none">
      <header className="flex items-start gap-4 border-b border-[var(--color-border)] px-5 py-4"><div className="min-w-0 flex-1"><h2 className="text-xl font-bold">Comments <span className="text-slate-400">{comments.length}</span></h2><p className="mt-1 line-clamp-3 text-sm leading-5 text-slate-400">{item.headline}</p></div><button autoFocus type="button" onClick={onClose} className="grid min-h-11 min-w-11 shrink-0 place-content-center rounded-full bg-white/10 outline-none hover:bg-white/15 focus-visible:ring-4 focus-visible:ring-amber-300/70" aria-label="Close comments"><X className="h-5 w-5" /></button></header>
      <div className="flex-1 overflow-y-auto overscroll-contain">
        {loading && <p className="p-6 text-slate-400">Loading comments.</p>}
        {error && <p role="alert" className="m-5 rounded-2xl border border-rose-400/30 bg-rose-400/10 p-4 text-rose-200">{error}</p>}
        {!loading && !error && comments.length === 0 && <div className="grid min-h-64 place-content-center px-8 text-center"><MessageCircle className="mx-auto h-9 w-9 text-slate-500" /><h3 className="mt-4 text-lg font-semibold">No comments yet</h3><p className="mt-2 text-sm leading-6 text-slate-400">Be the first to discuss this official update.</p></div>}
        {comments.map((comment) => <OfficialCommentItem key={comment.id} comment={comment} eventId={item.id} />)}
      </div>
      <footer className="border-t border-[var(--color-border)] bg-[var(--color-surface)] p-4">{isAuthenticated ? <form onSubmit={submit} className="flex items-center gap-2"><label className="sr-only" htmlFor={`official-comment-${item.id}`}>Add a comment</label><textarea id={`official-comment-${item.id}`} maxLength={10000} rows={1} value={body} onChange={(event) => setBody(event.target.value)} className="h-12 min-h-12 flex-1 resize-none rounded-2xl border border-[var(--color-border)] bg-[var(--color-bg)] px-4 py-3 text-[var(--color-text-1)] outline-none placeholder:text-[var(--color-text-3)] focus-visible:ring-4 focus-visible:ring-[var(--color-accent)]/70" placeholder="Add a comment." /><button disabled={submitting || !body.trim()} className="grid h-12 w-12 shrink-0 place-content-center rounded-full bg-[var(--color-accent)] text-[#18191A] disabled:opacity-50" aria-label="Post comment"><Send className="h-5 w-5" /></button></form> : <Link className="block rounded-full bg-[var(--color-accent)] px-5 py-3 text-center font-bold text-[#18191A]" to={`/login?next=${encodeURIComponent('/videos')}`}>Sign in to comment</Link>}</footer>
    </aside>
  </div>;
}

