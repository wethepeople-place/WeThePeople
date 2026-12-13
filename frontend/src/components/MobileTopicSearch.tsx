import { Search, X } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';

import type { FeedTopic } from './FeedTopicPicker';

type Props = { topics: FeedTopic[] };

export default function MobileTopicSearch({ topics }: Props) {
  const navigate = useNavigate();
  const [query, setQuery] = useState('');
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const normalizedQuery = query.trim().toLocaleLowerCase();
  const matches = normalizedQuery
    ? topics.filter((topic) => topic.title.toLocaleLowerCase().includes(normalizedQuery))
    : topics;

  useEffect(() => {
    if (!open) return;
    const closeOutside = (event: PointerEvent) => {
      if (!root.current?.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener('pointerdown', closeOutside);
    return () => document.removeEventListener('pointerdown', closeOutside);
  }, [open]);

  const choose = (slug: string) => {
    setOpen(false);
    setQuery('');
    navigate(slug ? `/videos?issue=${encodeURIComponent(slug)}` : '/videos');
  };

  return <div ref={root} className="relative z-30 sm:hidden" aria-label="Find a feed topic">
    <label className="relative block">
      <span className="sr-only">Search topics</span>
      <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[#94A3B8]" aria-hidden="true" />
      <input
        type="search"
        value={query}
        onChange={(event) => { setQuery(event.target.value); setOpen(true); }}
        onFocus={() => setOpen(true)}
        placeholder="Search topics"
        autoComplete="off"
        className="min-h-11 w-full rounded-xl border border-[#334155] bg-[#161C28] py-2 pl-10 pr-10 text-sm text-white shadow-[0_12px_30px_rgba(0,0,0,.16)] outline-none placeholder:text-[#94A3B8] focus:border-[#F5B800] focus:ring-1 focus:ring-[#F5B800]"
      />
      {query && <button
        type="button"
        aria-label="Clear topic search"
        onClick={() => { setQuery(''); setOpen(true); }}
        className="absolute right-1 top-1/2 grid h-9 w-9 -translate-y-1/2 place-items-center rounded-lg text-[#94A3B8] outline-none hover:text-white focus-visible:ring-2 focus-visible:ring-[#38BDF8]"
      >
        <X className="h-4 w-4" aria-hidden="true" />
      </button>}
    </label>

    {open && <div className="absolute left-0 right-0 top-full z-[70] mt-1 overflow-hidden rounded-xl border border-[#334155] bg-[#080E1A] shadow-2xl">
      <div role="listbox" aria-label="Mobile feed topics" className="max-h-[min(20rem,55vh)] overflow-y-auto p-1.5">
        <button type="button" role="option" aria-selected={false} onClick={() => choose('')} className="flex min-h-11 w-full items-center rounded-lg px-3 text-left text-sm font-semibold text-[#DDE2F4] hover:bg-[#1D2433] focus:bg-[#1D2433] focus:outline-none">
          All topics
        </button>
        {matches.map((topic) => <button
          key={topic.slug}
          type="button"
          role="option"
          aria-selected={false}
          onClick={() => choose(topic.slug)}
          className="flex min-h-11 w-full items-center rounded-lg px-3 text-left text-sm text-[#DDE2F4] hover:bg-[#1D2433] focus:bg-[#1D2433] focus:outline-none"
        >
          {topic.title}
        </button>)}
        {normalizedQuery && matches.length === 0 && <p className="px-3 py-5 text-center text-sm text-[#94A3B8]">No topics found</p>}
      </div>
    </div>}
  </div>;
}

