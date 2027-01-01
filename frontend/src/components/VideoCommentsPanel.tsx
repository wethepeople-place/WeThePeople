
import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { ChevronDown, ChevronUp, ImagePlus, MessageCircle, Send, X } from 'lucide-react';
import { Link } from 'react-router-dom';

import {
  createDiscussionReply,
  createDiscussion,
  createVideoComment,
  fetchPublicDiscussion,
  fetchVideoComments,
  getCachedPublicDiscussion,
  getCachedVideoComments,
  invalidateVideoComments,
  setDiscussionReaction,
  setDiscussionBookmark,
  setDiscussionReplyBookmark,
  setDiscussionReplyReaction,
  type DiscussionReaction,
  type PublicDiscussionDetail,
  type PublicDiscussionPost,
} from '../api/civic';
import { getApiBaseUrl } from '../api/client';
import { useAuth } from '../contexts/AuthContext';
import CommentActionBar from './CommentActionBar';

type Props = {
  videoId: string;
  videoCaption: string;
  open: boolean;
  onClose: () => void;
  onCommentPosted?: () => void;
  embedded?: boolean;
  fullScreenOnMobile?: boolean;
};

const publicImageUrl = (value?: string) => value?.startsWith('/') ? `${getApiBaseUrl()}${value}` : value;

function repostComment(authorName: string, body: string, sourceUrl: string) {
  const quote = body.length > 9000 ? `${body.slice(0, 9000)}...` : body;
  return createDiscussion({ body: `Reposted a comment from ${authorName}:\n\n"${quote}"\n\n${sourceUrl}` }).then(() => undefined);
}

function ReplyItem({ reply, videoId }: { reply: PublicDiscussionDetail['replies'][number]; videoId: string }) {
  const [reactions, setReactions] = useState(reply.reactions || { like: 0, insightful: 0, disagree: 0 });
  const [viewerReactions, setViewerReactions] = useState<DiscussionReaction[]>(reply.viewer_reactions || []);
  const [saved, setSaved] = useState(Boolean(reply.viewer_bookmarked));
  const shareUrl = `${window.location.origin}/watch/${encodeURIComponent(videoId)}?comments=1&comment=${reply.id}`;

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

  return <div className="rounded-xl bg-[var(--color-surface-2)] px-3 py-2.5">
    <p className="text-sm font-semibold text-[var(--color-accent-text)]">{reply.author.display_name}</p>
    <p className="mt-0.5 whitespace-pre-wrap text-sm leading-5 text-[var(--color-text-1)]">{reply.body}</p>
    {reply.image && <img src={publicImageUrl(reply.image.url)} alt={reply.image.alt_text || ''} width={reply.image.width} height={reply.image.height} className="mt-3 max-h-64 w-full rounded-xl bg-black object-contain" />}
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
      onRepost={() => repostComment(reply.author.display_name, reply.body, shareUrl)}
    />
  </div>;
}

function ReplyThread({ post, videoId, onReplyCreated, onReplyCountChange, refreshRevision, autoExpand = false, initialDetail = null }: { post: PublicDiscussionPost; videoId: string; onReplyCreated: (detail: PublicDiscussionDetail) => void; onReplyCountChange: (postId: number, count: number) => void; refreshRevision: number; autoExpand?: boolean; initialDetail?: PublicDiscussionDetail | null }) {
  const { isAuthenticated } = useAuth();
  const [expanded, setExpanded] = useState(false);
  const [detail, setDetail] = useState<PublicDiscussionDetail | null>(initialDetail);
  const [body, setBody] = useState('');
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [image, setImage] = useState<File | null>(null);
  const [imagePreview, setImagePreview] = useState('');
  const [imageAlt, setImageAlt] = useState('');
  const [reactions, setReactions] = useState(post.reactions || { like: 0, insightful: 0, disagree: 0 });
  const [viewerReactions, setViewerReactions] = useState<DiscussionReaction[]>(post.viewer_reactions || []);
  const [bookmarked, setBookmarked] = useState(Boolean(post.viewer_bookmarked));

  useEffect(() => () => { if (imagePreview) URL.revokeObjectURL(imagePreview); }, [imagePreview]);
  useEffect(() => {
    setReactions(post.reactions || { like: 0, insightful: 0, disagree: 0 });
    setViewerReactions(post.viewer_reactions || []);
    setBookmarked(Boolean(post.viewer_bookmarked));
  }, [post.reactions, post.viewer_bookmarked, post.viewer_reactions]);
  useEffect(() => {
    if (!autoExpand) return;
    setExpanded(true);
    if (initialDetail) {
      setDetail(initialDetail);
      onReplyCountChange(post.id, initialDetail.reply_total);
      return;
    }
    let cancelled = false;
    void fetchPublicDiscussion(post.id).then((next) => {
      if (cancelled) return;
      setDetail(next);
      onReplyCountChange(post.id, next.reply_total);
    }).catch((reason) => { if (!cancelled) setError(reason instanceof Error ? reason.message : 'Comments could not load.'); });
    return () => { cancelled = true; };
  }, [autoExpand, initialDetail, onReplyCountChange, post.id, post.reply_count, refreshRevision]);

  const chooseImage = (file?: File) => {
    if (imagePreview) URL.revokeObjectURL(imagePreview);
    setImage(file || null);
    setImagePreview(file ? URL.createObjectURL(file) : '');
  };

  const toggleReactionState = async (reaction: DiscussionReaction, enabled: boolean) => {
    const result = await setDiscussionReaction(post.id, reaction, enabled);
    setReactions(result.reactions);
    setViewerReactions((current) => enabled
      ? [...current.filter((value) => value !== reaction && value !== (reaction === 'like' ? 'disagree' : reaction === 'disagree' ? 'like' : '')), reaction]
      : current.filter((value) => value !== reaction));
  };

  const toggle = async () => {
    if (expanded) { setExpanded(false); return; }
    setExpanded(true);
    if (detail || post.reply_count === 0) return;
    try {
      const next = await fetchPublicDiscussion(post.id);
      setDetail(next);
      onReplyCountChange(post.id, next.reply_total);
    }
    catch (reason) { setError(reason instanceof Error ? reason.message : 'Replies could not load.'); }
  };

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setSubmitting(true); setError('');
    try {
      await createDiscussionReply(post.id, body, undefined, image ? { file: image, altText: imageAlt } : undefined);
      setBody('');
      chooseImage(); setImageAlt('');
      const next = await fetchPublicDiscussion(post.id);
      setDetail(next);
      onReplyCountChange(post.id, next.reply_total);
      onReplyCreated(next);
    } catch (reason) { setError(reason instanceof Error ? reason.message : 'Reply could not be posted.'); }
    finally { setSubmitting(false); }
  };

  return <article className="border-b border-[var(--color-border)] px-4 py-3.5">
    <div className="flex gap-2.5">
      <div aria-hidden="true" className="grid h-9 w-9 shrink-0 place-content-center rounded-full bg-[var(--color-accent)] font-bold text-[#18191A]">{post.author.display_name.slice(0, 1).toUpperCase()}</div>
      <div className="min-w-0 flex-1">
        <p className="font-semibold text-[var(--color-accent-text)]">{post.author.display_name}{post.author.is_demo && <span className="ml-2 rounded-full border border-[var(--color-accent)]/50 px-2 py-0.5 text-[10px] uppercase tracking-wide text-[var(--color-accent-text)]">Demo data</span>}</p>
        <p className="mt-0.5 whitespace-pre-wrap leading-5 text-[var(--color-text-1)]">{post.body}</p>
        {post.image && <img src={publicImageUrl(post.image.url)} alt={post.image.alt_text || ''} width={post.image.width} height={post.image.height} className="mt-3 max-h-72 w-full rounded-2xl bg-black object-contain" />}
        <div className="mt-1 flex items-center">
          <button type="button" className="inline-flex min-h-9 items-center gap-1.5 rounded-full px-1 text-sm font-semibold text-[var(--color-text-2)] outline-none hover:text-[var(--color-accent-text)] focus-visible:ring-2 focus-visible:ring-[var(--color-accent)]" aria-expanded={expanded} onClick={() => void toggle()}>
            {expanded ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}
            {post.reply_count ? `${post.reply_count} ${post.reply_count === 1 ? 'reply' : 'replies'}` : 'Reply'}
          </button>
        </div>
        <CommentActionBar
          authorName={post.author.display_name}
          body={post.body}
          shareUrl={`${window.location.origin}/watch/${encodeURIComponent(videoId)}?comments=1&comment=${post.id}`}
          loveCount={reactions.like || 0}
          dislikeCount={reactions.disagree || 0}
          loved={viewerReactions.includes('like')}
          disliked={viewerReactions.includes('disagree')}
          saved={bookmarked}
          onLove={(active) => toggleReactionState('like', active)}
          onDislike={(active) => toggleReactionState('disagree', active)}
          onSave={async (active) => { await setDiscussionBookmark(post.id, active); setBookmarked(active); }}
          onRepost={() => repostComment(post.author.display_name, post.body, `${window.location.origin}/watch/${encodeURIComponent(videoId)}?comments=1&comment=${post.id}`)}
        />
      </div>
    </div>
    {expanded && <div className="ml-11 mt-2 space-y-2">
      {detail?.replies.map((reply) => <ReplyItem key={reply.id} reply={reply} videoId={videoId} />)}
      {post.reply_count > 0 && !detail && !error && <p className="text-sm text-slate-400">Loading replies.</p>}
      {imagePreview && <div className="relative max-w-40"><img src={imagePreview} alt="Selected comment attachment" className="max-h-32 rounded-xl object-cover" /><button type="button" onClick={() => chooseImage()} aria-label="Remove selected image" className="absolute -right-2 -top-2 grid h-8 w-8 place-content-center rounded-full bg-slate-800"><X className="h-4 w-4" /></button></div>}
      {image && <input value={imageAlt} onChange={(event) => setImageAlt(event.target.value)} maxLength={500} placeholder="Describe the image (optional)" className="min-h-10 w-full rounded-xl border border-white/15 bg-black/30 px-3 text-sm text-white" />}
      {isAuthenticated ? <form className="flex items-center gap-2" onSubmit={submit}>
        <label className="sr-only" htmlFor={`reply-${post.id}`}>Reply to {post.author.display_name}</label>
        <textarea id={`reply-${post.id}`} maxLength={10000} rows={1} value={body} onChange={(event) => setBody(event.target.value)} className="h-12 min-h-12 flex-1 resize-none rounded-2xl border border-[var(--color-border)] bg-[var(--color-bg)] px-4 py-3 text-sm text-[var(--color-text-1)] outline-none placeholder:text-[var(--color-text-3)] focus-visible:ring-4 focus-visible:ring-[var(--color-accent)]/70" placeholder="Write a reply." />
        <label className="grid h-12 w-12 shrink-0 cursor-pointer place-content-center rounded-full bg-[var(--color-surface-2)] text-[var(--color-text-2)]" aria-label="Add image"><ImagePlus className="h-5 w-5" /><input type="file" accept="image/jpeg,image/png,image/webp" className="sr-only" onChange={(event) => chooseImage(event.target.files?.[0])} /></label>
        <button disabled={submitting || (!body.trim() && !image)} className="grid h-12 w-12 shrink-0 place-content-center rounded-full bg-[var(--color-accent)] text-[#18191A] outline-none focus-visible:ring-4 focus-visible:ring-[var(--color-accent)]/70 disabled:opacity-60" aria-label="Post reply"><Send className="h-5 w-5" /></button>
      </form> : <Link className="inline-block py-2 text-sm font-semibold text-[var(--color-accent-text)] underline" to={`/login?next=${encodeURIComponent(`/discuss/${post.id}`)}`}>Sign in to reply</Link>}
      {error && <p role="alert" className="text-sm text-rose-300">{error}</p>}
    </div>}
  </article>;
}

export default function VideoCommentsPanel({ videoId, videoCaption, open, onClose, onCommentPosted, embedded = false, fullScreenOnMobile = false }: Props) {
  const { isAuthenticated } = useAuth();
  const [items, setItems] = useState<PublicDiscussionPost[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [body, setBody] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [image, setImage] = useState<File | null>(null);
  const [imagePreview, setImagePreview] = useState('');
  const [imageAlt, setImageAlt] = useState('');
  const [captionExpanded, setCaptionExpanded] = useState(false);
  const [threadRevision, setThreadRevision] = useState(0);
  const [communityDetail, setCommunityDetail] = useState<PublicDiscussionDetail | null>(null);
  const communityPostId = /^community-([1-9][0-9]*)$/.exec(videoId)?.[1];
  const commentCount = videoId.startsWith('community-')
    ? items.reduce((sum, item) => sum + item.reply_count, 0)
    : items.reduce((sum, item) => sum + 1 + item.reply_count, 0);

  const applyCommunityDetail = (detail: PublicDiscussionDetail) => {
    setCommunityDetail(detail);
    setItems([detail as unknown as PublicDiscussionPost]);
  };

  const load = async (showSpinner = true) => {
    const cachedDetail = communityPostId ? getCachedPublicDiscussion(Number(communityPostId)) : null;
    const cachedVideo = communityPostId ? null : getCachedVideoComments(videoId);
    if (cachedDetail) applyCommunityDetail(cachedDetail);
    else if (cachedVideo) setItems(cachedVideo.items);
    else if (showSpinner) setLoading(true);
    setError('');
    try {
      if (communityPostId) {
        applyCommunityDetail(await fetchPublicDiscussion(Number(communityPostId), false, true));
      } else {
        setItems((await fetchVideoComments(videoId, false, true)).items);
      }
    }
    catch (reason) { setError(reason instanceof Error ? reason.message : 'Comments could not load.'); }
    finally { if (showSpinner) setLoading(false); }
  };

  useEffect(() => {
    if (!open) return;
    setCommunityDetail(null);
    const cachedDetail = communityPostId ? getCachedPublicDiscussion(Number(communityPostId)) : null;
    const cachedVideo = communityPostId ? null : getCachedVideoComments(videoId);
    if (cachedDetail) applyCommunityDetail(cachedDetail);
    else setItems(cachedVideo?.items || []);
    void load();
    const refreshIfVisible = () => {
      if (document.visibilityState === 'visible') void load(false);
    };
    const interval = window.setInterval(refreshIfVisible, 30_000);
    window.addEventListener('focus', refreshIfVisible);
    document.addEventListener('visibilitychange', refreshIfVisible);
    return () => {
      window.clearInterval(interval);
      window.removeEventListener('focus', refreshIfVisible);
      document.removeEventListener('visibilitychange', refreshIfVisible);
    };
  }, [open, videoId]);
  useEffect(() => () => { if (imagePreview) URL.revokeObjectURL(imagePreview); }, [imagePreview]);
  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => { if (event.key === 'Escape') onClose(); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, onClose]);

  const chooseImage = (file?: File) => {
    if (imagePreview) URL.revokeObjectURL(imagePreview);
    setImage(file || null);
    setImagePreview(file ? URL.createObjectURL(file) : '');
  };

  const syncReplyCount = useCallback((postId: number, count: number) => {
    setItems((current) => {
      let changed = false;
      const next = current.map((item) => {
        if (item.id !== postId || item.reply_count === count) return item;
        changed = true;
        return { ...item, reply_count: count };
      });
      return changed ? next : current;
    });
  }, []);

  const submit = async (event: FormEvent) => {
    event.preventDefault(); setSubmitting(true); setError('');
    try {
      await createVideoComment(videoId, body, image ? { file: image, altText: imageAlt } : undefined);
      onCommentPosted?.();
      setBody('');
      chooseImage(); setImageAlt('');
      setThreadRevision((value) => value + 1);
      await load(false);
    } catch (reason) { setError(reason instanceof Error ? reason.message : 'Comment could not be submitted.'); }
    finally { setSubmitting(false); }
  };

  if (!open) return null;
  const panel = <aside aria-label={`Comments for ${videoCaption}`} aria-modal={embedded ? undefined : 'true'} role={embedded ? undefined : 'dialog'} className={`flex min-h-0 w-full flex-col overflow-hidden border-l border-[var(--color-border)] bg-[var(--color-surface)] text-[var(--color-text-1)] ${embedded ? 'h-full' : fullScreenOnMobile ? 'h-[100dvh] rounded-none shadow-2xl md:h-full md:max-w-md' : 'h-[86vh] rounded-t-3xl shadow-2xl md:h-full md:max-w-md md:rounded-none'}`}>
      <header className={`flex items-start gap-3 border-b border-[var(--color-border)] px-4 py-3 ${embedded ? 'md:pr-20' : ''}`}>
        <div className="min-w-0 flex-1"><h2 className="text-xl font-bold">Comments <span className="text-[var(--color-text-3)]">{commentCount}</span></h2><p className={`mt-0.5 text-sm leading-5 text-[var(--color-text-3)] ${captionExpanded ? 'whitespace-pre-wrap' : 'line-clamp-3'}`}>{videoCaption}</p>{videoCaption.length > 120 && <button type="button" onClick={() => setCaptionExpanded((value) => !value)} className="mt-1 text-xs font-bold text-[var(--color-accent-text)] underline">{captionExpanded ? 'See less' : 'See more...'}</button>}</div>
        {!embedded && <button autoFocus type="button" onClick={onClose} className="grid min-h-11 min-w-11 shrink-0 place-content-center rounded-full bg-[var(--color-surface-2)] outline-none hover:brightness-110 focus-visible:ring-4 focus-visible:ring-[var(--color-accent)]/70" aria-label="Close comments"><X className="h-5 w-5" /></button>}
      </header>
      <div aria-label="Comment thread" className="min-h-0 flex-1 touch-pan-y overflow-y-auto overscroll-contain">
        {loading && <p className="p-6 text-slate-400">Loading comments.</p>}
        {error && <p role="alert" className="m-5 rounded-2xl border border-rose-400/30 bg-rose-400/10 p-4 text-rose-200">{error}</p>}
        {!loading && !error && items.length === 0 && <div className="grid min-h-64 place-content-center px-8 text-center"><MessageCircle className="mx-auto h-9 w-9 text-slate-500" /><h3 className="mt-4 text-lg font-semibold">No comments yet</h3><p className="mt-2 text-sm leading-6 text-slate-400">Be the first to respond.</p></div>}
        {!loading && items.map((post) => <ReplyThread key={post.id} post={post} videoId={videoId} refreshRevision={threadRevision} autoExpand={Boolean(communityPostId)} initialDetail={communityDetail?.id === post.id ? communityDetail : null} onReplyCreated={(next) => {
          invalidateVideoComments(videoId);
          onCommentPosted?.();
          setThreadRevision((value) => value + 1);
          if (communityPostId) applyCommunityDetail(next);
          else void load(false);
        }} onReplyCountChange={syncReplyCount} />)}
      </div>
      <footer className="shrink-0 border-t border-[var(--color-border)] bg-[var(--color-surface)] p-3 pb-[max(.75rem,env(safe-area-inset-bottom))] md:pb-3">
        {imagePreview && <div className="mb-3 flex items-start gap-3"><img src={imagePreview} alt="Selected comment attachment" className="max-h-28 max-w-36 rounded-xl object-cover" /><div className="flex-1"><input value={imageAlt} onChange={(event) => setImageAlt(event.target.value)} maxLength={500} placeholder="Describe the image (optional)" className="min-h-10 w-full rounded-xl border border-white/15 bg-white/5 px-3 text-sm text-white" /><button type="button" onClick={() => chooseImage()} className="mt-1 text-xs font-bold text-rose-300 underline">Remove image</button></div></div>}
        {isAuthenticated ? <form onSubmit={submit} className="flex items-center gap-2">
          <label className="sr-only" htmlFor={`video-comment-${videoId}`}>Add a comment</label>
          <textarea id={`video-comment-${videoId}`} maxLength={10000} rows={1} value={body} onChange={(event) => setBody(event.target.value)} className="h-12 min-h-12 flex-1 resize-none rounded-2xl border border-[var(--color-border)] bg-[var(--color-bg)] px-4 py-3 text-[var(--color-text-1)] outline-none placeholder:text-[var(--color-text-3)] focus-visible:ring-4 focus-visible:ring-[var(--color-accent)]/70" placeholder="Add a comment." />
          <label className="grid h-12 w-12 shrink-0 cursor-pointer place-content-center rounded-full bg-[var(--color-surface-2)] text-[var(--color-text-2)]" aria-label="Add image"><ImagePlus className="h-5 w-5" /><input type="file" accept="image/jpeg,image/png,image/webp" className="sr-only" onChange={(event) => chooseImage(event.target.files?.[0])} /></label>
          <button disabled={submitting || (!body.trim() && !image)} className="grid h-12 w-12 shrink-0 place-content-center rounded-full bg-[var(--color-accent)] text-[#18191A] outline-none focus-visible:ring-4 focus-visible:ring-[var(--color-accent)]/70 disabled:opacity-60" aria-label="Post comment"><Send className="h-5 w-5" /></button>
        </form> : <Link className="block rounded-full bg-[var(--color-accent)] px-5 py-3 text-center font-bold text-[#18191A] outline-none focus-visible:ring-4 focus-visible:ring-[var(--color-accent)]/70" to={`/login?next=${encodeURIComponent(`/videos/${videoId}?comments=1`)}`}>Sign in to comment</Link>}
      </footer>
    </aside>;
  if (embedded) return panel;
  return <div className="fixed inset-0 z-[90] flex items-end justify-end bg-black/70 md:items-stretch" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>{panel}</div>;
}



