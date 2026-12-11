import { MessageCircle, Send, X } from 'lucide-react';
import { useEffect, useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';

import { createGovernmentFeedComment, fetchGovernmentFeedComments, type GovernmentFeedComment, type GovernmentFeedEvent } from '../api/governmentFeed';
import { useAuth } from '../contexts/AuthContext';

type Props = { item: GovernmentFeedEvent; open: boolean; onClose: () => void; onComment: (count: number) => void };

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
    <aside aria-label={`Comments for ${item.headline}`} aria-modal="true" role="dialog" className="flex h-[86vh] w-full flex-col overflow-hidden rounded-t-3xl border-l border-white/10 bg-[#090d16] text-white shadow-2xl md:h-full md:max-w-md md:rounded-none">
      <header className="flex items-start gap-4 border-b border-white/10 px-5 py-4"><div className="min-w-0 flex-1"><h2 className="text-xl font-bold">Comments <span className="text-slate-400">{comments.length}</span></h2><p className="mt-1 line-clamp-3 text-sm leading-5 text-slate-400">{item.headline}</p></div><button autoFocus type="button" onClick={onClose} className="grid min-h-11 min-w-11 shrink-0 place-content-center rounded-full bg-white/10 outline-none hover:bg-white/15 focus-visible:ring-4 focus-visible:ring-amber-300/70" aria-label="Close comments"><X className="h-5 w-5" /></button></header>
      <div className="flex-1 overflow-y-auto overscroll-contain">
        {loading && <p className="p-6 text-slate-400">Loading comments.</p>}
        {error && <p role="alert" className="m-5 rounded-2xl border border-rose-400/30 bg-rose-400/10 p-4 text-rose-200">{error}</p>}
        {!loading && !error && comments.length === 0 && <div className="grid min-h-64 place-content-center px-8 text-center"><MessageCircle className="mx-auto h-9 w-9 text-slate-500" /><h3 className="mt-4 text-lg font-semibold">No comments yet</h3><p className="mt-2 text-sm leading-6 text-slate-400">Be the first to discuss this official update.</p></div>}
        {comments.map((comment) => <article key={comment.id} className="border-b border-white/10 px-5 py-5"><div className="flex gap-3"><div aria-hidden="true" className="grid h-9 w-9 shrink-0 place-content-center rounded-full bg-white/10 font-bold">{comment.author.display_name.slice(0, 1).toUpperCase()}</div><div className="min-w-0 flex-1"><p className="font-semibold">{comment.author.display_name}</p><p className="mt-1 whitespace-pre-wrap leading-6 text-slate-200">{comment.body}</p></div></div></article>)}
      </div>
      <footer className="border-t border-white/10 bg-[#090d16] p-4">{isAuthenticated ? <form onSubmit={submit} className="flex items-end gap-2"><label className="sr-only" htmlFor={`official-comment-${item.id}`}>Add a comment</label><textarea id={`official-comment-${item.id}`} maxLength={10000} rows={2} value={body} onChange={(event) => setBody(event.target.value)} className="min-h-12 flex-1 resize-none rounded-2xl border border-white/15 bg-white/5 px-4 py-3 text-white outline-none placeholder:text-slate-500 focus-visible:ring-4 focus-visible:ring-amber-300/70" placeholder="Add a comment." /><button disabled={submitting || !body.trim()} className="grid min-h-12 min-w-12 place-content-center rounded-full bg-amber-300 text-slate-950 disabled:opacity-50" aria-label="Post comment"><Send className="h-5 w-5" /></button></form> : <Link className="block rounded-full bg-amber-300 px-5 py-3 text-center font-bold text-slate-950" to={`/login?next=${encodeURIComponent('/videos')}`}>Sign in to comment</Link>}</footer>
    </aside>
  </div>;
}
