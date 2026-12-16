import { Heart, ThumbsDown } from 'lucide-react';
import { useEffect, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';

import { fetchPublicDiscussion, fetchVideoComments, setDiscussionReaction, setDiscussionReplyReaction } from '../api/civic';
import { fetchGovernmentFeedComments, setGovernmentFeedCommentReaction } from '../api/governmentFeed';
import { useAuth } from '../contexts/AuthContext';

type Reaction = 'like' | 'disagree';
type ViewerReaction = Reaction | 'insightful';
type Comment = {
  id: number;
  body: string;
  author: { display_name: string };
  reactions?: Partial<Record<ViewerReaction, number>>;
  viewer_reactions?: ViewerReaction[];
};
type Props = {
  kind: 'post' | 'video' | 'official';
  id: string | number;
  count: number;
  onComments: () => void;
};

/** Posts with comments always load up to three previews so they are visibly open in the feed. */
export default function FeedCommentPreview({ kind, id, count, onComments }: Props) {
  const { authedFetch, isAuthenticated } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();
  const [comments, setComments] = useState<Comment[] | null>(null);
  const [pending, setPending] = useState('');
  const [actionError, setActionError] = useState('');
  const [expandedComments, setExpandedComments] = useState<Set<number>>(() => new Set());
  const previewCount = Math.min(count, 3);

  useEffect(() => {
    if (count < 1) {
      setComments(null);
      return;
    }
    let cancelled = false;
    setComments(null);
    const load = async () => {
      try {
        const next = kind === 'official'
          ? await fetchGovernmentFeedComments(String(id), undefined, true)
          : kind === 'post' || String(id).startsWith('community-')
            ? (await fetchPublicDiscussion(kind === 'post' ? Number(id) : Number(String(id).slice('community-'.length)), true)).replies
            : (await fetchVideoComments(String(id), true)).items;
        if (!cancelled) setComments(next.slice(0, 3));
      } catch { if (!cancelled) setComments([]); }
    };
    void load();
    return () => { cancelled = true; };
  }, [kind, id, count]);

  const react = async (comment: Comment, reaction: Reaction) => {
    if (!isAuthenticated) {
      const next = `${location.pathname}${location.search}${location.hash}`;
      navigate(`/login?next=${encodeURIComponent(next)}`);
      return;
    }
    if (pending) return;
    setPending(`${comment.id}:${reaction}`); setActionError('');
    const active = !comment.viewer_reactions?.includes(reaction);
    try {
      let updated: Comment;
      if (kind === 'official') {
        updated = await setGovernmentFeedCommentReaction(authedFetch, comment.id, reaction, active);
      } else {
        const isReply = kind === 'post' || String(id).startsWith('community-');
        const result = isReply
          ? await setDiscussionReplyReaction(comment.id, reaction, active)
          : await setDiscussionReaction(comment.id, reaction, active);
        updated = {
          ...comment,
          reactions: { like: result.reactions.like || 0, disagree: result.reactions.disagree || 0 },
          viewer_reactions: active ? [reaction] : [],
        };
      }
      setComments((current) => current?.map((item) => item.id === comment.id ? updated : item) || current);
    } catch (reason) {
      setActionError(reason instanceof Error ? reason.message : 'Comment reaction could not be saved.');
    } finally {
      setPending('');
    }
  };

  if (count < 1) return null;
  return <div
    className="mt-3 border-t border-[#263042] pt-2.5 [overflow-anchor:none]"
    style={{ minHeight: `${previewCount * 80 + 52}px` }}
    aria-label="WeThePeople comment previews"
    aria-busy={comments === null}
  >
    {comments === null && Array.from({ length: previewCount }, (_, index) => <div key={index} data-comment-preview-placeholder className="flex h-20 items-center px-1" aria-hidden="true">
      <span className="h-3 w-full max-w-md rounded bg-[#263042]" />
    </div>)}
    {comments?.map((comment) => {
      const loved = comment.viewer_reactions?.includes('like') || false;
      const disliked = comment.viewer_reactions?.includes('disagree') || false;
      const expanded = expandedComments.has(comment.id);
      const needsExpansion = comment.body.length > 80 || comment.body.split('\n').length > 3;
      return <div key={comment.id} className="flex min-h-20 w-full min-w-0 items-start gap-1 rounded-md px-1 py-2 text-sm leading-5 text-[#CBD5E1] hover:bg-white/5">
        <div className="min-w-0 flex-1">
          <button type="button" onClick={onComments} className="block w-full text-left outline-none focus-visible:ring-2 focus-visible:ring-[#38BDF8]">
            <span className={`${expanded ? '' : 'line-clamp-3'} whitespace-pre-line break-words`}><strong className="text-[#F8C21A]">{comment.author.display_name}</strong>{' '}<span className="text-[#F1F5F9]">{comment.body}</span></span>
          </button>
          {needsExpansion && <button type="button" aria-expanded={expanded} onClick={() => setExpandedComments((current) => {
            const next = new Set(current);
            if (next.has(comment.id)) next.delete(comment.id); else next.add(comment.id);
            return next;
          })} className="mt-1 min-h-8 rounded px-1 text-xs font-bold text-[#F8C21A] outline-none hover:underline focus-visible:ring-2 focus-visible:ring-[#38BDF8]">{expanded ? 'Show less' : 'View more'}</button>}
        </div>
        <button type="button" title="Love comment" aria-label={`Love comment by ${comment.author.display_name}, ${comment.reactions?.like || 0}`} aria-pressed={loved} disabled={Boolean(pending)} onClick={() => void react(comment, 'like')} className={`inline-flex h-9 min-w-9 shrink-0 items-center justify-center gap-1 rounded-full px-2 text-xs font-semibold outline-none hover:bg-white/10 focus-visible:ring-2 focus-visible:ring-amber-300 disabled:opacity-50 ${loved ? 'bg-amber-300/10 text-amber-300' : 'text-slate-400'}`}><Heart className={`h-4 w-4 ${loved ? 'fill-current' : ''}`} /><span>{comment.reactions?.like || 0}</span></button>
        <button type="button" title="Dislike comment" aria-label={`Dislike comment by ${comment.author.display_name}, ${comment.reactions?.disagree || 0}`} aria-pressed={disliked} disabled={Boolean(pending)} onClick={() => void react(comment, 'disagree')} className={`inline-flex h-9 min-w-9 shrink-0 items-center justify-center gap-1 rounded-full px-2 text-xs font-semibold outline-none hover:bg-white/10 focus-visible:ring-2 focus-visible:ring-rose-300 disabled:opacity-50 ${disliked ? 'bg-rose-400/10 text-rose-300' : 'text-slate-400'}`}><ThumbsDown className={`h-4 w-4 ${disliked ? 'fill-current' : ''}`} /><span>{comment.reactions?.disagree || 0}</span></button>
      </div>;
    })}
    <span className="sr-only" aria-live="polite">{actionError}</span>
    {comments && comments.length > 0 && <button type="button" onClick={onComments} className="mt-2 inline-flex min-h-11 w-full items-center justify-center rounded-lg border border-[#334155] bg-white/[0.03] px-3 text-center text-xs font-bold text-[#F8C21A] outline-none transition hover:border-[#64748B] hover:bg-white/[0.07] focus-visible:ring-2 focus-visible:ring-[#38BDF8]">
      {count > comments.length ? `View all ${count} comments` : 'Join the conversation'}
    </button>}
    {comments && comments.length === 0 && <button type="button" onClick={onComments} className="mt-2 inline-flex min-h-11 w-full items-center justify-center rounded-lg border border-[#334155] bg-white/[0.03] px-3 text-center text-xs font-bold text-[#F8C21A] outline-none transition hover:border-[#64748B] hover:bg-white/[0.07] focus-visible:ring-2 focus-visible:ring-[#38BDF8]">
      Open comments
    </button>}
  </div>;
}



