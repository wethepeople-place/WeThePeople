import { useCallback, useEffect, useMemo, useRef, useState, type KeyboardEvent as ReactKeyboardEvent } from 'react';
import { useNavigate } from 'react-router-dom';
import { AnimatePresence, motion } from 'framer-motion';
import {
  BookOpen,
  BriefcaseBusiness,
  Building2,
  FileText,
  Landmark,
  Lightbulb,
  MessageSquare,
  Search,
  UserRound,
  Video,
  X,
  type LucideIcon,
} from 'lucide-react';

import { fastSearch, type FastSearchResult, type SearchEntityType } from '../api/search';
import { subscribeToSearchOpen } from './searchBus';
import { getSiteIdentity } from '../siteIdentity';

const GROUPS: Array<{ types: SearchEntityType[]; label: string; icon: LucideIcon }> = [
  { types: ['politician', 'state_legislator'], label: 'People', icon: UserRound },
  { types: ['bill'], label: 'Bills', icon: FileText },
  { types: ['promise'], label: 'Promises', icon: BookOpen },
  { types: ['company'], label: 'Companies', icon: Building2 },
  { types: ['issue'], label: 'Issues', icon: Landmark },
  { types: ['video'], label: 'Videos', icon: Video },
  { types: ['discussion'], label: 'Posts', icon: MessageSquare },
  { types: ['solution'], label: 'Solutions', icon: Lightbulb },
  { types: ['story'], label: 'Stories', icon: BookOpen },
];

function resultTypeLabel(type: SearchEntityType) {
  if (type === 'discussion') return 'Post';
  return type === 'state_legislator' ? 'State legislator' : type.replace('_', ' ');
}

export default function GlobalSearch() {
  const site = getSiteIdentity();
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState('');
  const [results, setResults] = useState<FastSearchResult[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [activeIndex, setActiveIndex] = useState(-1);
  const inputRef = useRef<HTMLInputElement>(null);
  const debounceRef = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const abortRef = useRef<AbortController | undefined>(undefined);
  const navigate = useNavigate();

  const close = useCallback(() => setOpen(false), []);
  const grouped = useMemo(() => GROUPS.map((group) => ({
    ...group,
    results: results.filter((result) => group.types.includes(result.entity_type)),
  })).filter((group) => group.results.length > 0), [results]);

  useEffect(() => subscribeToSearchOpen(() => setOpen(true)), []);

  useEffect(() => {
    function handleShortcut(event: globalThis.KeyboardEvent) {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault();
        setOpen(true);
      }
      if (event.key === 'Escape') close();
    }
    window.addEventListener('keydown', handleShortcut);
    return () => window.removeEventListener('keydown', handleShortcut);
  }, [close]);

  useEffect(() => {
    if (!open) return;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    const timer = window.setTimeout(() => inputRef.current?.focus(), 50);
    return () => {
      document.body.style.overflow = previousOverflow;
      window.clearTimeout(timer);
    };
  }, [open]);

  useEffect(() => () => {
    if (debounceRef.current) clearTimeout(debounceRef.current);
    abortRef.current?.abort();
  }, []);

  function runSearch(value: string) {
    setQuery(value);
    setError('');
    setActiveIndex(-1);
    if (debounceRef.current) clearTimeout(debounceRef.current);
    abortRef.current?.abort();
    if (value.trim().length < 2) {
      setResults([]);
      setLoading(false);
      return;
    }
    debounceRef.current = setTimeout(async () => {
      const controller = new AbortController();
      abortRef.current = controller;
      setLoading(true);
      try {
        const response = await fastSearch(value.trim(), { limit: 30, signal: controller.signal });
        setResults(response.results);
      } catch (searchError) {
        if ((searchError as Error).name !== 'AbortError') {
          setError('Search is temporarily unavailable. Please try again.');
          setResults([]);
        }
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    }, 220);
  }

  function go(path: string) {
    close();
    if (path.startsWith('http')) {
      window.open(path, '_blank', 'noopener,noreferrer');
      return;
    }
    navigate(path);
  }

  function handleKeyDown(event: ReactKeyboardEvent<HTMLInputElement>) {
    if (event.key === 'ArrowDown') {
      event.preventDefault();
      setActiveIndex((current) => Math.min(current + 1, results.length - 1));
    } else if (event.key === 'ArrowUp') {
      event.preventDefault();
      setActiveIndex((current) => Math.max(current - 1, -1));
    } else if (event.key === 'Enter') {
      event.preventDefault();
      if (activeIndex >= 0 && results[activeIndex]) go(results[activeIndex].url);
      else if (query.trim().length >= 2) go(`/search?q=${encodeURIComponent(query.trim())}`);
    }
  }

  return <AnimatePresence>
    {open && <motion.div
      className="fixed inset-0 z-[10000] flex items-start justify-center px-3 pt-[8vh] sm:pt-[12vh]"
      initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}
      role="dialog" aria-modal="true" aria-label={`Search ${site.name}`}
    >
      <button className="absolute inset-0 bg-black/75 backdrop-blur-sm" onClick={close} aria-label="Close search" />
      <motion.section
        className="relative flex max-h-[80vh] w-full max-w-2xl flex-col overflow-hidden rounded-2xl border border-white/15 bg-[#0b111b] shadow-2xl"
        initial={{ y: -12, scale: .98 }} animate={{ y: 0, scale: 1 }} exit={{ y: -12, scale: .98 }}
      >
        <div className="flex items-center gap-3 border-b border-white/10 px-4 py-3 sm:px-5">
          <Search className="h-5 w-5 shrink-0 text-[#d8b84a]" aria-hidden="true" />
          <input
            ref={inputRef} value={query} onChange={(event) => runSearch(event.target.value)}
            onKeyDown={handleKeyDown} type="search"
            placeholder="Search people, bills, promises, companies, issues..."
            className="min-w-0 flex-1 bg-transparent text-base text-white outline-none placeholder:text-white/35"
            aria-label="Search the site"
          />
          {loading && <span className="h-4 w-4 animate-spin rounded-full border-2 border-white/20 border-t-[#d8b84a]" aria-label="Searching" />}
          <button onClick={close} className="rounded-lg p-1.5 text-white/50 hover:bg-white/10 hover:text-white" aria-label="Close search"><X className="h-5 w-5" /></button>
        </div>

        <div className="overflow-y-auto p-2 sm:p-3">
          {query.trim().length < 2 && <div className="px-3 py-8 text-center text-sm text-white/45">Type at least two characters to search the entire site.</div>}
          {error && <div className="px-3 py-8 text-center text-sm text-red-300">{error}</div>}
          {!loading && !error && query.trim().length >= 2 && results.length === 0 && <div className="px-3 py-8 text-center text-sm text-white/45">No results for “{query.trim()}”.</div>}

          {grouped.map((group) => <div key={group.label} className="mb-3 last:mb-0">
            <div className="flex items-center gap-2 px-3 pb-1.5 pt-1 text-[11px] font-bold uppercase tracking-[.14em] text-white/40">
              <group.icon className="h-3.5 w-3.5" aria-hidden="true" />{group.label}
            </div>
            {group.results.map((result) => {
              const index = results.indexOf(result);
              return <button key={`${result.entity_type}-${result.entity_id}`} onMouseEnter={() => setActiveIndex(index)} onClick={() => go(result.url)}
                className={`block w-full rounded-xl px-3 py-2.5 text-left transition ${index === activeIndex ? 'bg-white/10' : 'hover:bg-white/[.06]'}`}>
                <div className="flex items-start justify-between gap-3">
                  <span className="min-w-0">
                    <span className="block truncate text-sm font-semibold text-white">{result.title}</span>
                    {result.snippet && <span className="mt-0.5 block line-clamp-2 text-xs leading-5 text-white/45">{result.snippet}</span>}
                  </span>
                  <span className="shrink-0 rounded-full border border-white/10 px-2 py-0.5 text-[10px] capitalize text-white/40">{resultTypeLabel(result.entity_type)}</span>
                </div>
              </button>;
            })}
          </div>)}

          {query.trim().length >= 2 && <button onClick={() => go(`/jobs?q=${encodeURIComponent(query.trim())}`)} className="mt-1 flex w-full items-center gap-3 rounded-xl px-3 py-2.5 text-left hover:bg-white/[.06]">
            <BriefcaseBusiness className="h-4 w-4 text-[#aac7ff]" aria-hidden="true" />
            <span className="text-sm text-white/75">Search federal jobs for “{query.trim()}”</span>
          </button>}
        </div>

        {query.trim().length >= 2 && <div className="border-t border-white/10 p-3">
          <button onClick={() => go(`/search?q=${encodeURIComponent(query.trim())}`)} className="w-full rounded-xl bg-[#c5a028] px-4 py-2.5 text-sm font-bold text-[#07090c] hover:bg-[#d8b84a]">View all search results</button>
        </div>}
      </motion.section>
    </motion.div>}
  </AnimatePresence>;
}
