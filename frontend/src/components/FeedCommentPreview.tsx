import { useEffect, useState } from 'react';

import { fetchPublicDiscussion, fetchVideoComments } from '../api/civic';
import { fetchGovernmentFeedComments } from '../api/governmentFeed';

type Comment = { id: number; body: string; author: { display_name: string } };
type Props = {
  kind: 'post' | 'video' | 'official';
  id: string | number;
  count: number;
  onComments: () => void;
};

/** Posts with comments always load up to three previews so they are visibly open in the feed. */
export default function FeedCommentPreview({ kind, id, count, onComments }: Props) {
  const [comments, setComments] = useState<Comment[] | null>(null);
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

  if (count < 1) return null;
  return <div
    className="mt-3 border-t border-[#263042] pt-2.5 [overflow-anchor:none]"
    style={{ minHeight: `${previewCount * 48 + 52}px` }}
    aria-label="WeThePeople comment previews"
    aria-busy={comments === null}
  >
    {comments === null && Array.from({ length: previewCount }, (_, index) => <div key={index} data-comment-preview-placeholder className="flex h-12 items-center px-1" aria-hidden="true">
      <span className="h-3 w-full max-w-md rounded bg-[#263042]" />
    </div>)}
    {comments?.map((comment) => <button key={comment.id} type="button" onClick={onComments} className="flex h-12 w-full min-w-0 items-center rounded-md px-1 text-left text-sm leading-5 text-[#CBD5E1] outline-none hover:bg-white/5 focus-visible:ring-2 focus-visible:ring-[#38BDF8]">
      <span className="line-clamp-2 whitespace-pre-line break-words"><strong className="text-[#F1F5F9]">{comment.author.display_name}</strong>{' '}<span className="text-[#F8C21A]">{comment.body}</span></span>
    </button>)}
    {comments && comments.length > 0 && <button type="button" onClick={onComments} className="mt-1 h-10 rounded-md px-1 text-left text-xs font-semibold text-[#F8C21A] outline-none hover:underline focus-visible:ring-2 focus-visible:ring-[#38BDF8]">
      {count > comments.length ? `View all ${count} comments` : 'Join the conversation'}
    </button>}
    {comments && comments.length === 0 && <button type="button" onClick={onComments} className="h-10 rounded-md px-1 text-left text-xs font-semibold text-[#F8C21A] outline-none hover:underline focus-visible:ring-2 focus-visible:ring-[#38BDF8]">
      Open comments
    </button>}
  </div>;
}
