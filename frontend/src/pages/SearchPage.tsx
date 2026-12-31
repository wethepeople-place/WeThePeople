import { useEffect, useMemo, useState, type FormEvent } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import {
  ArrowUpRight,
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
  type LucideIcon,
} from 'lucide-react';

import { getSiteIdentity } from '../siteIdentity';
import { fastSearch, type FastSearchResult, type SearchEntityType } from '../api/search';

type FilterKey = 'all' | 'people' | 'bill' | 'promise' | 'company' | 'issue' | 'video' | 'discussion' | 'solution' | 'story' | 'jobs';

const FILTERS: Array<{ key: FilterKey; label: string; types?: SearchEntityType[] }> = [
  { key: 'all', label: 'All' },
  { key: 'people', label: 'People', types: ['politician', 'state_legislator'] },
  { key: 'bill', label: 'Bills', types: ['bill'] },
  { key: 'promise', label: 'Promises', types: ['promise'] },
  { key: 'company', label: 'Companies', types: ['company'] },
  { key: 'issue', label: 'Issues', types: ['issue'] },
  { key: 'video', label: 'Videos', types: ['video'] },
  { key: 'discussion', label: 'Posts', types: ['discussion'] },
  { key: 'solution', label: 'Solutions', types: ['solution'] },
  { key: 'story', label: 'Stories', types: ['story'] },
  { key: 'jobs', label: 'Jobs' },
];

const TYPE_META: Record<SearchEntityType, { label: string; icon: LucideIcon; color: string }> = {
  politician: { label: 'Politician', icon: UserRound, color: '#d8b84a' },
  state_legislator: { label: 'State legislator', icon: UserRound, color: '#d8b84a' },
  company: { label: 'Company', icon: Building2, color: '#aac7ff' },
  bill: { label: 'Bill', icon: FileText, color: '#d8b84a' },
  story: { label: 'Story', icon: BookOpen, color: '#c4a7ff' },
  issue: { label: 'Issue', icon: Landmark, color: '#4fdbc8' },
  promise: { label: 'Promise', icon: BookOpen, color: '#f6c177' },
  video: { label: 'Video', icon: Video, color: '#ff8a80' },
  discussion: { label: 'Post', icon: MessageSquare, color: '#8bd5ca' },
  solution: { label: 'Solution', icon: Lightbulb, color: '#a6da95' },
};

function ResultCard({ result }: { result: FastSearchResult }) {
  const meta = TYPE_META[result.entity_type];
  const Icon = meta.icon;
  const content = <>
    <span className="mt-0.5 grid h-10 w-10 shrink-0 place-items-center rounded-xl border border-white/10 bg-white/[.04]" style={{ color: meta.color }}><Icon className="h-5 w-5" aria-hidden="true" /></span>
    <span className="min-w-0 flex-1">
      <span className="flex flex-wrap items-center gap-2">
        <span className="text-base font-bold text-[#f1f4fa]">{result.title}</span>
        <span className="rounded-full border border-white/10 px-2 py-0.5 text-[10px] font-bold uppercase tracking-[.08em] text-[#8b91a0]">{meta.label}</span>
        {result.sector && <span className="text-xs capitalize text-[#687080]">{result.sector}</span>}
      </span>
      {result.snippet && <span className="mt-1.5 block line-clamp-3 text-sm leading-6 text-[#a9b0bf]">{result.snippet}</span>}
    </span>
    <ArrowUpRight className="mt-1 h-4 w-4 shrink-0 text-[#687080]" aria-hidden="true" />
  </>;
  const className = 'flex gap-3 rounded-2xl border border-white/10 bg-[#0d1520] p-4 transition hover:border-[#c5a028]/50 hover:bg-[#111b29]';
  return result.url.startsWith('http')
    ? <a href={result.url} target="_blank" rel="noreferrer" className={className}>{content}</a>
    : <Link to={result.url} className={className}>{content}</Link>;
}

export default function SearchPage() {
  const searchLabel = `Search ${getSiteIdentity().name}`;
  const [searchParams, setSearchParams] = useSearchParams();
  const urlQuery = searchParams.get('q') || '';
  const requestedFilter = searchParams.get('type') as FilterKey | null;
  const activeFilter = FILTERS.some((filter) => filter.key === requestedFilter) ? requestedFilter as FilterKey : 'all';
  const [input, setInput] = useState(urlQuery);
  const [results, setResults] = useState<FastSearchResult[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  const filter = useMemo(() => FILTERS.find((item) => item.key === activeFilter) || FILTERS[0], [activeFilter]);

  useEffect(() => setInput(urlQuery), [urlQuery]);

  useEffect(() => {
    if (urlQuery.trim().length < 2 || activeFilter === 'jobs') {
      setResults([]);
      setLoading(false);
      return;
    }
    const controller = new AbortController();
    setLoading(true);
    setError('');
    fastSearch(urlQuery.trim(), { types: filter.types, limit: 100, signal: controller.signal })
      .then((response) => setResults(response.results))
      .catch((searchError) => {
        if ((searchError as Error).name !== 'AbortError') setError('Search is temporarily unavailable. Please try again.');
      })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [urlQuery, activeFilter, filter.types]);

  function submit(event: FormEvent) {
    event.preventDefault();
    const next = new URLSearchParams(searchParams);
    if (input.trim()) next.set('q', input.trim()); else next.delete('q');
    setSearchParams(next);
  }

  function chooseFilter(key: FilterKey) {
    const next = new URLSearchParams(searchParams);
    if (key === 'all') next.delete('type'); else next.set('type', key);
    setSearchParams(next);
  }

  const showJobs = activeFilter === 'all' || activeFilter === 'jobs';

  return <main className="min-h-screen bg-[#080e17] text-white" style={{ fontFamily: '"Instrument Sans", Inter, sans-serif' }}>
    <section className="border-b border-white/10 bg-[radial-gradient(circle_at_25%_0%,rgba(197,160,40,.13),transparent_35%)] px-4 py-10 sm:px-6 sm:py-14">
      <div className="mx-auto max-w-5xl">
        <p className="text-xs font-bold uppercase tracking-[.18em] text-[#d8b84a]">Find anything</p>
        <h1 className="mt-2 text-3xl font-black tracking-tight sm:text-5xl">{searchLabel}</h1>
        <p className="mt-3 max-w-2xl text-sm leading-6 text-[#a9b0bf] sm:text-base">People, legislation, promises, companies, issues, community posts, videos, solutions, stories, and federal jobs—one search.</p>
        <form onSubmit={submit} className="mt-7 flex overflow-hidden rounded-xl border border-white/15 bg-[#0b111b] shadow-xl focus-within:border-[#c5a028]/70">
          <Search className="ml-4 mt-3.5 h-5 w-5 shrink-0 text-[#d8b84a]" aria-hidden="true" />
          <input value={input} onChange={(event) => setInput(event.target.value)} type="search" aria-label={searchLabel} placeholder="Try a politician, bill, issue, or company..." className="min-h-12 min-w-0 flex-1 bg-transparent px-3 text-base outline-none placeholder:text-[#687080]" autoFocus />
          <button className="m-1.5 rounded-lg bg-[#c5a028] px-4 text-sm font-bold text-[#07090c] hover:bg-[#d8b84a] sm:px-6">Search</button>
        </form>
      </div>
    </section>

    <section className="mx-auto max-w-5xl px-4 py-6 sm:px-6 sm:py-9">
      <div className="flex gap-2 overflow-x-auto pb-3" aria-label="Search filters">
        {FILTERS.map((item) => <button key={item.key} onClick={() => chooseFilter(item.key)} className={`shrink-0 rounded-full border px-3 py-1.5 text-xs font-bold transition ${activeFilter === item.key ? 'border-[#c5a028] bg-[#c5a028] text-[#07090c]' : 'border-white/10 bg-white/[.03] text-[#a9b0bf] hover:border-white/25 hover:text-white'}`}>{item.label}</button>)}
      </div>

      {urlQuery.trim().length < 2 && <div className="py-20 text-center text-[#687080]">Enter at least two characters to begin.</div>}
      {loading && <div className="flex items-center justify-center gap-3 py-20 text-sm text-[#a9b0bf]"><span className="h-5 w-5 animate-spin rounded-full border-2 border-white/20 border-t-[#d8b84a]" />Searching the site...</div>}
      {error && <div className="py-20 text-center text-red-300">{error}</div>}

      {!loading && !error && urlQuery.trim().length >= 2 && <>
        <div className="mb-4 flex items-center justify-between gap-3">
          <h2 className="text-sm font-bold text-[#d7dce7]">{activeFilter === 'jobs' ? 'Federal jobs' : `${results.length} result${results.length === 1 ? '' : 's'}`} for “{urlQuery}”</h2>
        </div>
        <div className="space-y-3">{results.map((result) => <ResultCard key={`${result.entity_type}-${result.entity_id}`} result={result} />)}</div>
        {showJobs && <Link to={`/jobs?q=${encodeURIComponent(urlQuery.trim())}`} className="mt-3 flex items-center gap-3 rounded-2xl border border-[#aac7ff]/25 bg-[#0d1520] p-4 transition hover:border-[#aac7ff]/60 hover:bg-[#111b29]">
          <span className="grid h-10 w-10 place-items-center rounded-xl bg-[#aac7ff]/10 text-[#aac7ff]"><BriefcaseBusiness className="h-5 w-5" /></span>
          <span className="flex-1"><span className="block font-bold text-[#f1f4fa]">Search federal jobs for “{urlQuery}”</span><span className="mt-1 block text-sm text-[#8b91a0]">Open live USAJOBS listings and filter by title, agency, or location.</span></span>
          <ArrowUpRight className="h-4 w-4 text-[#687080]" />
        </Link>}
        {results.length === 0 && !showJobs && <div className="py-16 text-center text-[#687080]">No {filter.label.toLowerCase()} matched this search.</div>}
      </>}
    </section>
  </main>;
}
