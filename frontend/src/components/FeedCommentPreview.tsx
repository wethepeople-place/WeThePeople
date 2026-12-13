import { useEffect, useRef, useState } from 'react';

import { fetchPublicDiscussion, fetchVideoComments } from '../api/civic';
import { fetchGovernmentFeedComments } from '../api/governmentFeed';

type Comment = { id: number; body: string; author: { display_name: string } };
type Props = {
  kind: 'post' | 'video' | 'official';
  id: string | number;
  count: number;
  onComments: () => void;
};

/** Keep the feed short and defer comment requests until a post approaches the viewport. */
export default function FeedCommentPreview({ kind, id, count, onComments }: Props) {
  const node = useRef<HTMLDivElement>(null);
  const [visible, setVisible] = useState(false);
  const [comments, setComments] = useState<Comment[]>([]);

  useEffect(() => {
    if (count < 1 || visible || !node.current) return;
    if (typeof IntersectionObserver === 'undefined') { setVisible(true); return; }
    const observer = new IntersectionObserver(([entry]) => {
      if (entry.isIntersecting) { setVisible(true); observer.disconnect(); }
    }, { rootMargin: '300px' });
    observer.observe(node.current);
    return () => observer.disconnect();
  }, [count, visible]);

  useEffect(() => {
    if (!visible || count < 1) return;
    let cancelled = false;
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
  }, [kind, id, count, visible]);

  if (count < 1) return null;
  return <div ref={node} className="mt-3 border-t border-[#263042] pt-2.5" aria-label="WeThePeople comment previews">
    {comments.map((comment) => <button key={comment.id} type="button" onClick={onComments} className="block w-full min-w-0 rounded-md px-1 py-1.5 text-left text-sm leading-5 text-[#CBD5E1] outline-none hover:bg-white/5 focus-visible:ring-2 focus-visible:ring-[#38BDF8]">
      <span className="line-clamp-2 whitespace-pre-line break-words"><strong className="text-[#F1F5F9]">{comment.author.display_name}</strong>{' '}<span className="text-[#F8C21A]">{comment.body}</span></span>
    </button>)}
    {comments.length > 0 && <button type="button" onClick={onComments} className="mt-1 min-h-9 rounded-md px-1 text-left text-xs font-semibold text-[#F8C21A] outline-none hover:underline focus-visible:ring-2 focus-visible:ring-[#38BDF8]">
      {count > comments.length ? `View all ${count} comments` : 'Join the conversation'}
    </button>}
  </div>;
}
