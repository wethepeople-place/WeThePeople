import { ChevronDown, Plus, Search } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';

export type FeedTopic = { slug: string; title: string };

type Props = { currentTopic: FeedTopic; topics: FeedTopic[]; onAddAgenda?: () => void };

export default function FeedTopicPicker({ currentTopic, topics, onAddAgenda }: Props) {
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState('');
  const root = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const search = useRef<HTMLInputElement>(null);
  const choices = topics.filter((topic) => topic.slug !== currentTopic.slug);
  const normalizedQuery = query.trim().toLocaleLowerCase();
  const filteredChoices = normalizedQuery
    ? choices.filter((topic) => topic.title.toLocaleLowerCase().includes(normalizedQuery))
    : choices;

  useEffect(() => {
    if (!open) {
      setQuery('');
      return;
    }
    // iOS Safari zooms the page when a small input is focused. Keep the
    // desktop keyboard shortcut, but let touch users opt into the search
    // field by tapping it so changing topics cannot leave the feed zoomed.
    const finePointer = window.matchMedia?.('(hover: hover) and (pointer: fine)').matches ?? true;
    if (finePointer) search.current?.focus();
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
    navigate(slug ? `/?issue=${encodeURIComponent(slug)}` : '/');
  };

  const addAgenda = () => {
    setOpen(false);
    if (onAddAgenda) onAddAgenda();
    else navigate('/agenda?compose=agenda');
  };

  return <div ref={root} className="relative z-20 inline-flex max-w-full">
    <button
      ref={trigger}
      type="button"
      aria-label={`Choose feed topic from ${currentTopic.title}`}
      aria-haspopup="listbox"
      aria-expanded={open}
      onClick={() => setOpen((value) => !value)}
      className="inline-flex min-h-9 max-w-[260px] items-center gap-2 rounded-md border border-transparent bg-transparent py-1 pl-0 pr-1 text-left text-[11px] font-bold uppercase tracking-[0.08em] text-[var(--color-text-2)] outline-none hover:text-[var(--color-text-1)] focus:border-[var(--color-border)] focus:bg-[var(--color-surface)] focus:px-2 focus-visible:ring-2 focus-visible:ring-[var(--color-text-3)]"
    >
      <span className="truncate">{currentTopic.title}</span>
      <ChevronDown className={`h-3.5 w-3.5 shrink-0 transition-transform ${open ? 'rotate-180' : ''}`} aria-hidden="true" />
    </button>

    {open && <div
      className="absolute left-0 top-full z-[60] mt-1 w-[min(19rem,calc(100vw-2rem))] overflow-hidden rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] text-sm normal-case tracking-normal text-[var(--color-text-2)] shadow-2xl"
    >
      <label className="relative m-2 block">
        <span className="sr-only">Search topics</span>
        <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[var(--color-text-3)]" aria-hidden="true" />
        <input
          ref={search}
          type="search"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          placeholder="Search topics"
          autoComplete="off"
          className="min-h-10 w-full rounded-md border border-[var(--color-border)] bg-[var(--color-surface-2)] py-2 pl-9 pr-3 text-base text-[var(--color-text-1)] outline-none placeholder:text-[var(--color-text-3)] focus:border-[var(--color-text-3)] focus:ring-1 focus:ring-[var(--color-text-3)] sm:text-sm"
        />
      </label>
      <div role="listbox" aria-label="Feed topics" className="max-h-72 overflow-y-auto p-1.5 pt-0">
        <button type="button" role="option" aria-selected={false} onClick={() => choose(currentTopic.slug)} className="flex min-h-10 w-full items-center rounded-md px-3 text-left font-semibold text-[var(--color-text-2)] hover:bg-[var(--color-surface-2)] hover:text-[var(--color-text-1)] focus:bg-[var(--color-surface-2)] focus:text-[var(--color-text-1)] focus:outline-none">
          Watch only {currentTopic.title}
        </button>
        <button type="button" role="option" aria-selected={false} onClick={() => choose('')} className="flex min-h-10 w-full items-center rounded-md px-3 text-left font-semibold text-[var(--color-text-2)] hover:bg-[var(--color-surface-2)] hover:text-[var(--color-text-1)] focus:bg-[var(--color-surface-2)] focus:text-[var(--color-text-1)] focus:outline-none">
          All topics
        </button>
        {choices.length > 0 && <div className="mx-2 mt-1 border-t border-[var(--color-border)] px-1 pb-1 pt-2 text-[10px] font-bold uppercase tracking-[0.08em] text-[var(--color-text-3)]">Other topics</div>}
        {filteredChoices.map((topic) => <button
          key={topic.slug}
          type="button"
          role="option"
          aria-selected={false}
          onClick={() => choose(topic.slug)}
          className="flex min-h-10 w-full items-center rounded-md px-3 text-left text-[var(--color-text-2)] hover:bg-[var(--color-surface-2)] hover:text-[var(--color-text-1)] focus:bg-[var(--color-surface-2)] focus:text-[var(--color-text-1)] focus:outline-none"
        >
          {topic.title}
        </button>)}
        {normalizedQuery && filteredChoices.length === 0 && <p className="px-3 py-4 text-center text-sm text-[var(--color-text-3)]">No topics found</p>}
      </div>
      <div className="border-t border-[var(--color-border)] p-1.5">
        <button type="button" onClick={addAgenda} className="flex min-h-11 w-full items-center gap-2 rounded-md px-3 text-left font-bold text-[var(--color-text-2)] outline-none hover:bg-[var(--color-surface-2)] hover:text-[var(--color-text-1)] focus:bg-[var(--color-surface-2)] focus:text-[var(--color-text-1)] focus-visible:ring-2 focus-visible:ring-[var(--color-text-3)]">
          <Plus className="h-4 w-4 shrink-0" aria-hidden="true" />
          Add New Agenda
        </button>
      </div>
    </div>}
  </div>;
}
