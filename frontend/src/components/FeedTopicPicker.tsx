import { ChevronDown } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';

export type FeedTopic = { slug: string; title: string };

type Props = { currentTopic: FeedTopic; topics: FeedTopic[] };

export default function FeedTopicPicker({ currentTopic, topics }: Props) {
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const choices = topics.filter((topic) => topic.slug !== currentTopic.slug);

  useEffect(() => {
    if (!open) return;
    const closeOutside = (event: PointerEvent) => {
      if (!root.current?.contains(event.target as Node)) setOpen(false);
    };
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key !== 'Escape') return;
      setOpen(false);
      trigger.current?.focus();
    };
    document.addEventListener('pointerdown', closeOutside);
    window.addEventListener('keydown', closeOnEscape);
    return () => {
      document.removeEventListener('pointerdown', closeOutside);
      window.removeEventListener('keydown', closeOnEscape);
    };
  }, [open]);

  const choose = (slug: string) => {
    setOpen(false);
    navigate(slug ? `/videos?issue=${encodeURIComponent(slug)}` : '/videos');
  };

  return <div ref={root} className="relative z-20 inline-flex max-w-full">
    <button
      ref={trigger}
      type="button"
      aria-label={`Choose feed topic from ${currentTopic.title}`}
      aria-haspopup="listbox"
      aria-expanded={open}
      onClick={() => setOpen((value) => !value)}
      className="inline-flex min-h-9 max-w-[260px] items-center gap-2 rounded-md border border-transparent bg-transparent py-1 pl-0 pr-1 text-left text-[11px] font-bold uppercase tracking-[0.08em] text-[#F5B800] outline-none hover:text-[#FFCA28] focus:border-[#475569] focus:bg-[#080E1A] focus:px-2 focus-visible:ring-2 focus-visible:ring-[#38BDF8]"
    >
      <span className="truncate">{currentTopic.title}</span>
      <ChevronDown className={`h-3.5 w-3.5 shrink-0 transition-transform ${open ? 'rotate-180' : ''}`} aria-hidden="true" />
    </button>

    {open && <div
      role="listbox"
      aria-label="Feed topics"
      className="absolute left-0 top-full z-[60] mt-1 max-h-80 w-[min(19rem,calc(100vw-2rem))] overflow-y-auto rounded-lg border border-[#334155] bg-[#080E1A] p-1.5 text-sm normal-case tracking-normal text-[#DDE2F4] shadow-2xl"
    >
      <button type="button" role="option" aria-selected={false} onClick={() => choose(currentTopic.slug)} className="flex min-h-10 w-full items-center rounded-md px-3 text-left font-semibold hover:bg-[#1D2433] focus:bg-[#1D2433] focus:outline-none">
        Watch only {currentTopic.title}
      </button>
      <button type="button" role="option" aria-selected={false} onClick={() => choose('')} className="flex min-h-10 w-full items-center rounded-md px-3 text-left font-semibold hover:bg-[#1D2433] focus:bg-[#1D2433] focus:outline-none">
        All topics
      </button>
      {choices.length > 0 && <div className="mx-2 mt-1 border-t border-[#263042] px-1 pb-1 pt-2 text-[10px] font-bold uppercase tracking-[0.08em] text-[#64748B]">Other topics</div>}
      {choices.map((topic) => <button
        key={topic.slug}
        type="button"
        role="option"
        aria-selected={false}
        onClick={() => choose(topic.slug)}
        className="flex min-h-10 w-full items-center rounded-md px-3 text-left hover:bg-[#1D2433] focus:bg-[#1D2433] focus:outline-none"
      >
        {topic.title}
      </button>)}
    </div>}
  </div>;
}
