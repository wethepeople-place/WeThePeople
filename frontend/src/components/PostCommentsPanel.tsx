import { useEffect, useState, type FormEvent } from 'react';
import { ImagePlus, MessageCircle, Send, X } from 'lucide-react';
import { Link } from 'react-router-dom';

import { createDiscussion, createDiscussionReply, fetchPublicDiscussion, setDiscussionReplyBookmark, setDiscussionReplyReaction, type DiscussionReaction, type PublicDiscussionDetail, type PublicDiscussionPost } from '../api/civic';
import { getApiBaseUrl } from '../api/client';
import { useAuth } from '../contexts/AuthContext';
import CommentActionBar from './CommentActionBar';

type Props = { post: PublicDiscussionPost; open: boolean; onClose: () => void; onReply?: (replyCount: number) => void };
const publicImageUrl = (value?: string) => value?.startsWith('/') ? `${getApiBaseUrl()}${value}` : value;

function PostReply({ reply, postId }: { reply: PublicDiscussionDetail['replies'][number]; postId: number }) {
  const [reactions, setReactions] = useState(reply.reactions || { like: 0, insightful: 0, disagree: 0 });
  const [viewerReactions, setViewerReactions] = useState<DiscussionReaction[]>(reply.viewer_reactions || []);
  const [saved, setSaved] = useState(Boolean(reply.viewer_bookmarked));
  const shareUrl = `${window.location.origin}/?post=${postId}&comment=${reply.id}`;

  useEffect(() => {
    setReactions(reply.reactions || { like: 0, insightful: 0, disagree: 0 });
    setViewerReactions(reply.viewer_reactions || []);
    setSaved(Boolean(reply.viewer_bookmarked));
  }, [reply.reactions, reply.viewer_bookmarked, reply.viewer_reactions]);

  const react = async (reaction: 'like' | 'disagree', enabled: boolean) => {
    const result = await setDiscussionReplyReaction(reply.id, reaction, enabled);
    setReactions(result.reactions);
    setViewerReactions((current) => enabled
      ? [...current.filter((value) => value !== reaction && value !== (reaction === 'like' ? 'disagree' : 'like')), reaction]
      : current.filter((value) => value !== reaction));
  };

  const repost = async () => {
    const quote = reply.body.length > 9000 ? `${reply.body.slice(0, 9000)}...` : reply.body;
    await createDiscussion({ body: `Reposted a comment from ${reply.author.display_name}:\n\n"${quote}"\n\n${shareUrl}` });
  };

  return <article className="border-b border-[var(--color-border)] px-4 py-3.5">
    <div className="flex gap-3">
      <div aria-hidden="true" className="grid h-9 w-9 shrink-0 place-content-center rounded-full bg-white/10 font-bold">{reply.author.display_name.slice(0, 1).toUpperCase()}</div>
      <div className="min-w-0 flex-1">
        <p className="font-semibold text-[var(--color-accent-text)]">{reply.author.display_name}</p>
        <p className="mt-0.5 whitespace-pre-wrap leading-5 text-[var(--color-text-1)]">{reply.body}</p>
        {reply.image && <img src={publicImageUrl(reply.image.url)} alt={reply.image.alt_text || ''} width={reply.image.width} height={reply.image.height} className="mt-3 max-h-72 w-full rounded-2xl bg-black object-contain" />}
        <CommentActionBar
          authorName={reply.author.display_name}
          body={reply.body}
          shareUrl={shareUrl}
          loveCount={reactions.like || 0}
          dislikeCount={reactions.disagree || 0}
          loved={viewerReactions.includes('like')}
          disliked={viewerReactions.includes('disagree')}
          saved={saved}
          onLove={(active) => react('like', active)}
          onDislike={(active) => react('disagree', active)}
          onSave={async (active) => { await setDiscussionReplyBookmark(reply.id, active); setSaved(active); }}
          onRepost={repost}
        />
      </div>
    </div>
  </article>;
}

export default function PostCommentsPanel({ post, open, onClose, onReply }: Props) {
  const { isAuthenticated } = useAuth();
  const [detail, setDetail] = useState<PublicDiscussionDetail | null>(null);
  const [body, setBody] = useState('');
  const [loading, setLoading] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');
  const [image, setImage] = useState<File | null>(null);
  const [imagePreview, setImagePreview] = useState('');
  const [imageAlt, setImageAlt] = useState('');
  const [postExpanded, setPostExpanded] = useState(false);

  const load = async (showSpinner = true) => {
    if (showSpinner) setLoading(true); setError('');
    try {
      const next = await fetchPublicDiscussion(post.id);
      setDetail(next);
      return next;
    }
    catch (reason) { setError(reason instanceof Error ? reason.message : 'Comments could not load.'); return null; }
    finally { if (showSpinner) setLoading(false); }
  };

  useEffect(() => {
    if (!open) return;
    void load();
    const interval = window.setInterval(() => void load(false), 5000);
    return () => window.clearInterval(interval);
  }, [open, post.id]);
  useEffect(() => () => { if (imagePreview) URL.revokeObjectURL(imagePreview); }, [imagePreview]);
  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => { if (event.key === 'Escape') onClose(); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose, open]);

  const chooseImage = (file?: File) => {
    if (imagePreview) URL.revokeObjectURL(imagePreview);
    setImage(file || null);
    setImagePreview(file ? URL.createObjectURL(file) : '');
  };

  const submit = async (event: FormEvent) => {
    event.preventDefault(); setSubmitting(true); setError('');
    try {
      await createDiscussionReply(post.id, body.trim(), undefined, image ? { file: image, altText: imageAlt } : undefined);
      setBody(''); chooseImage(); setImageAlt('');
      const next = await load(false);
      if (next) onReply?.(next.reply_total);
    }
    catch (reason) { setError(reason instanceof Error ? reason.message : 'Comment could not be posted.'); }
    finally { setSubmitting(false); }
  };

  if (!open) return null;
  const replies = detail?.replies || [];
  return <div className="fixed inset-0 z-[90] flex items-end justify-end bg-black/70 md:items-stretch" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>
    <aside aria-label={`Comments for post by ${post.author.display_name}`} aria-modal="true" role="dialog" className="flex h-[86vh] w-full flex-col overflow-hidden rounded-t-3xl border-l border-[var(--color-border)] bg-[var(--color-surface)] text-[var(--color-text-1)] shadow-2xl md:h-full md:max-w-md md:rounded-none">
      <header className="flex items-start gap-4 border-b border-[var(--color-border)] px-5 py-4">
        <div className="min-w-0 flex-1"><h2 className="text-xl font-bold">Comments <span className="text-slate-400">{replies.length}</span></h2><p className={`mt-1 text-sm leading-5 text-slate-400 ${postExpanded ? 'whitespace-pre-wrap' : 'line-clamp-3'}`}>{post.body}</p>{post.body.length > 120 && <button type="button" onClick={() => setPostExpanded((value) => !value)} className="mt-1 text-xs font-bold text-amber-300 underline">{postExpanded ? 'See less' : 'See more...'}</button>}</div>
        <button autoFocus type="button" onClick={onClose} className="grid min-h-11 min-w-11 shrink-0 place-content-center rounded-full bg-white/10 outline-none hover:bg-white/15 focus-visible:ring-4 focus-visible:ring-amber-300/70" aria-label="Close comments"><X className="h-5 w-5" /></button>
      </header>
      <div className="flex-1 overflow-y-auto overscroll-contain">
        {loading && <p className="p-6 text-slate-400">Loading comments.</p>}
        {error && <p role="alert" className="m-5 rounded-2xl border border-rose-400/30 bg-rose-400/10 p-4 text-rose-200">{error}</p>}
        {!loading && !error && replies.length === 0 && <div className="grid min-h-64 place-content-center px-8 text-center"><MessageCircle className="mx-auto h-9 w-9 text-slate-500" /><h3 className="mt-4 text-lg font-semibold">No comments yet</h3><p className="mt-2 text-sm leading-6 text-slate-400">Be the first to respond to this post.</p></div>}
        {replies.map((reply) => <PostReply key={reply.id} reply={reply} postId={post.id} />)}
      </div>
      <footer className="border-t border-[var(--color-border)] bg-[var(--color-surface)] p-4">
        {imagePreview && <div className="mb-3 flex items-start gap-3"><img src={imagePreview} alt="Selected comment attachment" className="max-h-28 max-w-36 rounded-xl object-cover" /><div className="flex-1"><input value={imageAlt} onChange={(event) => setImageAlt(event.target.value)} maxLength={500} placeholder="Describe the image (optional)" className="min-h-10 w-full rounded-xl border border-white/15 bg-white/5 px-3 text-sm text-white" /><button type="button" onClick={() => chooseImage()} className="mt-1 text-xs font-bold text-rose-300 underline">Remove image</button></div></div>}
        {isAuthenticated ? <form onSubmit={submit} className="flex items-center gap-2"><label className="sr-only" htmlFor={`post-comment-${post.id}`}>Add a comment</label><textarea id={`post-comment-${post.id}`} maxLength={10000} rows={1} value={body} onChange={(event) => setBody(event.target.value)} className="h-12 min-h-12 flex-1 resize-none rounded-2xl border border-[var(--color-border)] bg-[var(--color-bg)] px-4 py-3 text-[var(--color-text-1)] outline-none placeholder:text-[var(--color-text-3)] focus-visible:ring-4 focus-visible:ring-[var(--color-accent)]/70" placeholder="Add a comment." /><label className="grid h-12 w-12 shrink-0 cursor-pointer place-content-center rounded-full bg-[var(--color-surface-2)] text-[var(--color-text-2)]" aria-label="Add image"><ImagePlus className="h-5 w-5" /><input type="file" accept="image/jpeg,image/png,image/webp" className="sr-only" onChange={(event) => chooseImage(event.target.files?.[0])} /></label><button disabled={submitting || (!body.trim() && !image)} className="grid h-12 w-12 shrink-0 place-content-center rounded-full bg-[var(--color-accent)] text-[#18191A] outline-none focus-visible:ring-4 focus-visible:ring-[var(--color-accent)]/70 disabled:opacity-50" aria-label="Post comment"><Send className="h-5 w-5" /></button></form> : <Link className="block rounded-full bg-[var(--color-accent)] px-5 py-3 text-center font-bold text-[#18191A]" to={`/login?next=${encodeURIComponent(`/videos?post=${post.id}`)}`}>Sign in to comment</Link>}
      </footer>
    </aside>
  </div>;
}




