import { useEffect, useMemo, useState } from 'react';
import {
  ArrowRight,
  ChevronDown,
  ExternalLink,
  Info,
  Landmark,
  PlayCircle,
  Search,
  X,
  Zap,
} from 'lucide-react';
import { Link } from 'react-router-dom';

import { fetchAgendaProposals, type AgendaProposal } from '../api/civic';
import { fetchIssueAgenda, type AgendaIssue, type AgendaTopic, type IssueAgenda } from '../api/issues';
import AgendaPreferenceQuiz from '../components/AgendaPreferenceQuiz';
import { openChatAgent } from '../components/chatAgentBus';

type AgendaFilter = 'all' | 'economy' | 'health' | 'governance';

const filterOptions: Array<{ id: AgendaFilter; label: string }> = [
  { id: 'all', label: 'All priorities' },
  { id: 'economy', label: 'Economy & costs' },
  { id: 'health', label: 'Health & well-being' },
  { id: 'governance', label: 'Government & society' },
];

const formatSurveyDates = (start: string, end: string) => {
  const formatter = new Intl.DateTimeFormat('en-US', {
    month: 'short', day: 'numeric', year: 'numeric', timeZone: 'UTC',
  });
  return `${formatter.format(new Date(`${start}T00:00:00Z`))} to ${formatter.format(new Date(`${end}T00:00:00Z`))}`;
};

const categoryFor = (item: Pick<AgendaIssue, 'slug' | 'title'>): Exclude<AgendaFilter, 'all'> => {
  const value = `${item.slug} ${item.title}`.toLowerCase();
  if (/health|medicare|medicaid|drug|hunger|poverty|homeless|social-security|environment|climate/.test(value)) return 'health';
  if (/econom|inflation|cost|housing|rent|education|student|job|employment|tax|food|budget|debt|wage|trade|tariff/.test(value)) return 'economy';
  return 'governance';
};

const rankStyle = (rank: number) => {
  if (rank === 1) return 'bg-[#E5B842] text-[#1D2738]';
  if (rank === 2) return 'bg-[#0037B0] text-white';
  if (rank === 3) return 'bg-[#5D6B82] text-white';
  return 'bg-[#E9EEF8] text-[#30415E]';
};

function IssueActions({ item, compact = false }: { item: Pick<AgendaIssue, 'slug' | 'title'>; compact?: boolean }) {
  const shared = compact ? 'min-h-10 flex-1 px-2 text-[11px] sm:text-xs' : 'min-h-11 flex-1 px-3 text-xs';
  return <div className="relative z-10 flex gap-2" aria-label={`${item.title} actions`}>
    <Link to={`/issues/${item.slug}#watch`} aria-label={`${item.title} videos`} className={`${shared} inline-flex items-center justify-center gap-1.5 rounded-md border border-[#CCD5E3] bg-white font-bold text-[#26354D] transition hover:border-[#0037B0] hover:text-[#0037B0] focus:outline-none focus-visible:ring-4 focus-visible:ring-blue-200`}>
      <PlayCircle className="h-4 w-4" aria-hidden="true" /> Videos
    </Link>
    <Link to={`/issues/${item.slug}#legislation`} aria-label={`${item.title} bills`} className={`${shared} inline-flex items-center justify-center gap-1.5 rounded-md border border-[#CCD5E3] bg-white font-bold text-[#26354D] transition hover:border-[#0037B0] hover:text-[#0037B0] focus:outline-none focus-visible:ring-4 focus-visible:ring-blue-200`}>
      <Landmark className="h-4 w-4" aria-hidden="true" /> Bills
    </Link>
    <Link to={`/act?target_type=issue&target_id=${item.slug}`} aria-label={`Act on ${item.title}`} className={`${shared} inline-flex items-center justify-center gap-1.5 rounded-md bg-[#E5B842] font-black text-[#182337] transition hover:bg-[#D6A72A] focus:outline-none focus-visible:ring-4 focus-visible:ring-yellow-200`}>
      <Zap className="h-4 w-4" aria-hidden="true" /> ACT
    </Link>
  </div>;
}

function FeaturedIssueCard({ item }: { item: AgendaIssue }) {
  return <article className="group relative flex h-full flex-col rounded-lg border border-[#D8DFEA] bg-white p-4 shadow-[0_2px_10px_rgba(31,52,88,0.06)] transition hover:border-[#9BACCA] hover:shadow-[0_5px_18px_rgba(31,52,88,0.12)] sm:p-5">
    <Link to={`/issues/${item.slug}`} aria-label={`Open ${item.title} issue page`} className="absolute inset-0 rounded-lg outline-none focus-visible:ring-4 focus-visible:ring-blue-200" />
    <div className="flex items-start justify-between gap-3">
      <span className={`inline-flex h-9 min-w-9 items-center justify-center rounded-md px-2 font-mono text-sm font-black ${rankStyle(item.rank)}`} aria-label={`Agenda position ${item.rank}`}>#{item.rank}</span>
      <span className="font-mono text-2xl font-black tracking-tight text-[#0037B0]" aria-label={`${item.priority_share} percent named this priority`}>{item.priority_share}%</span>
    </div>
    <h3 className="mt-4 font-display text-xl font-black leading-tight text-[#182337] sm:text-2xl">{item.title}</h3>
    <p className="mt-2 min-h-[3.75rem] text-sm leading-5 text-[#5B677B]">{item.evidence_note || item.summary || 'Reviewed receipts are being assembled.'}</p>
    <div className="mt-4 h-2 overflow-hidden rounded-full bg-[#E4E9F1]" role="progressbar" aria-label={item.priority_note} aria-valuemin={0} aria-valuemax={100} aria-valuenow={item.priority_share}>
      <div className="h-full rounded-full bg-[#0037B0]" style={{ width: `${Math.min(100, item.priority_share)}%` }} />
    </div>
    <div className="mt-auto pt-5">
      <IssueActions item={item} />
      <span className="mt-4 inline-flex items-center gap-1 text-sm font-black text-[#0037B0] group-hover:underline">
        View full issue <ArrowRight className="h-4 w-4 transition group-hover:translate-x-0.5" aria-hidden="true" />
      </span>
    </div>
  </article>;
}

function RankedIssueRow({ item }: { item: AgendaIssue }) {
  return <article className="group relative rounded-lg border border-[#D8DFEA] bg-white p-4 shadow-[0_1px_5px_rgba(31,52,88,0.04)] transition hover:border-[#9BACCA] hover:shadow-[0_5px_18px_rgba(31,52,88,0.1)] sm:p-5">
    <Link to={`/issues/${item.slug}`} aria-label={`Open ${item.title} issue page`} className="absolute inset-0 rounded-lg outline-none focus-visible:ring-4 focus-visible:ring-blue-200" />
    <div className="grid gap-4 md:grid-cols-[3.5rem_minmax(0,1fr)_7rem_19rem] md:items-center">
      <span className={`inline-flex h-10 w-12 items-center justify-center rounded-md font-mono text-sm font-black ${rankStyle(item.rank)}`} aria-label={`Agenda position ${item.rank}`}>#{item.rank}</span>
      <div className="min-w-0">
        <div className="flex items-start justify-between gap-3 md:block">
          <h3 className="font-display text-xl font-black leading-tight text-[#182337]">{item.title}</h3>
          <span className="shrink-0 font-mono text-xl font-black text-[#0037B0] md:hidden" aria-label={`${item.priority_share} percent named this priority`}>{item.priority_share}%</span>
        </div>
        <p className="mt-1 line-clamp-2 text-sm leading-5 text-[#667288]">{item.evidence_note || item.summary || 'Reviewed receipts are being assembled.'}</p>
        <span className="mt-2 inline-flex items-center gap-1 text-xs font-black text-[#0037B0] group-hover:underline">
          View issue <ArrowRight className="h-3.5 w-3.5 transition group-hover:translate-x-0.5" aria-hidden="true" />
        </span>
      </div>
      <div className="hidden md:block">
        <span className="font-mono text-xl font-black text-[#0037B0]" aria-label={`${item.priority_share} percent named this priority`}>{item.priority_share}%</span>
        <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-[#E4E9F1]" role="progressbar" aria-label={item.priority_note} aria-valuemin={0} aria-valuemax={100} aria-valuenow={item.priority_share}>
          <div className="h-full rounded-full bg-[#0037B0]" style={{ width: `${Math.min(100, item.priority_share)}%` }} />
        </div>
      </div>
      <IssueActions item={item} compact />
    </div>
  </article>;
}

function AdditionalAgendaCard({ item }: { item: AgendaTopic }) {
  return <article className="group relative flex h-full flex-col rounded-lg border border-[#9DB7E4] bg-white p-5 shadow-[0_2px_10px_rgba(31,52,88,0.06)] transition hover:border-[#6F94D2] hover:shadow-[0_5px_18px_rgba(31,52,88,0.12)]">
    <Link to={`/issues/${item.slug}`} aria-label={`Open ${item.title} issue page`} className="absolute inset-0 rounded-lg outline-none focus-visible:ring-4 focus-visible:ring-blue-200" />
    <span className="w-fit rounded-full bg-[#E8EEFB] px-3 py-1 font-mono text-[10px] font-black uppercase tracking-[.14em] text-[#0037B0]">{item.community_number ? `Community agenda #${item.community_number}` : 'Community-added agenda'}</span>
    <h3 className="mt-4 font-display text-2xl font-black leading-tight text-[#182337]">{item.title}</h3>
    <p className="mt-2 text-sm leading-6 text-[#5B677B]">{item.summary || 'This civic agenda is ready for community posts, videos, bills, and action.'}</p>
    <div className="mt-auto pt-5">
      <IssueActions item={item} />
      <span className="mt-4 inline-flex items-center gap-1 text-sm font-black text-[#0037B0] group-hover:underline">
        View full agenda <ArrowRight className="h-4 w-4 transition group-hover:translate-x-0.5" aria-hidden="true" />
      </span>
    </div>
  </article>;
}

export default function AgendaPage() {
  const [agenda, setAgenda] = useState<IssueAgenda | null>(null);
  const [error, setError] = useState('');
  const [query, setQuery] = useState('');
  const [activeFilter, setActiveFilter] = useState<AgendaFilter>('all');
  const [methodologyOpen, setMethodologyOpen] = useState(false);
  const [proposals, setProposals] = useState<AgendaProposal[]>([]);

  useEffect(() => {
    let active = true;
    fetchIssueAgenda().then((value) => active && setAgenda(value)).catch(() => active && setError('The public-priorities agenda is temporarily unavailable.'));
    return () => { active = false; };
  }, []);

  useEffect(() => {
    let active = true;
    fetchAgendaProposals('proposed')
      .then((value) => { if (active) setProposals(value.items); })
      .catch(() => { if (active) setProposals([]); });
    return () => { active = false; };
  }, []);

  const normalizedQuery = query.trim().toLowerCase();
  const isFiltering = activeFilter !== 'all' || normalizedQuery.length > 0;
  const matchingItems = useMemo(() => {
    const items = agenda?.items || [];
    return items.filter((item) => {
      const matchesCategory = activeFilter === 'all' || categoryFor(item) === activeFilter;
      const searchable = `${item.title} ${item.summary || ''} ${item.evidence_note || ''}`.toLowerCase();
      return matchesCategory && (!normalizedQuery || searchable.includes(normalizedQuery));
    });
  }, [activeFilter, agenda, normalizedQuery]);

  const matchingAdditionalItems = useMemo(() => {
    const items = agenda?.additional_items || [];
    return items.filter((item) => {
      const matchesCategory = activeFilter === 'all' || categoryFor(item) === activeFilter;
      const searchable = `${item.title} ${item.summary || ''}`.toLowerCase();
      return matchesCategory && (!normalizedQuery || searchable.includes(normalizedQuery));
    });
  }, [activeFilter, agenda, normalizedQuery]);

  const quizItems = useMemo(() => {
    if (!agenda) return [];
    return [
      ...agenda.items,
      ...agenda.additional_items.map((item, index) => ({
        rank: agenda.items.length + (item.community_number || index + 1),
        slug: item.slug,
        title: item.title,
        summary: item.summary,
        evidence_note: null,
      })),
    ];
  }, [agenda]);

  const featuredItems = !isFiltering ? (agenda?.items.slice(0, 3) || []) : [];
  const listItems = isFiltering ? matchingItems : (agenda?.items.slice(3) || []);
  const resultCount = matchingItems.length + matchingAdditionalItems.length;
  const clearFilters = () => { setQuery(''); setActiveFilter('all'); };

  return <main id="main-content" className="min-h-screen bg-[#F7F9FD] pb-32 text-[#182337] md:pb-20">
    <section className="border-b border-[#D7DEEA] bg-[#F0F4FC] px-4 py-8 sm:px-6 md:py-12">
      <div className="mx-auto grid max-w-6xl gap-8 lg:grid-cols-[minmax(0,1.45fr)_minmax(20rem,.75fr)] lg:items-start">
        <div>
          <p className="font-mono text-xs font-black uppercase tracking-[.18em] text-[#0037B0]">We the People / 2026 Agenda</p>
          <h1 className="mt-3 max-w-3xl font-display text-4xl font-black leading-[1.04] tracking-tight text-[#17243A] sm:text-5xl md:text-6xl">What Americans want government to work on.</h1>
          <p className="mt-5 max-w-2xl text-base leading-7 text-[#536078] sm:text-lg">Twenty survey-ranked priorities, plus community-added civic agendas, connected to the videos, bills, evidence, and actions that move each issue forward.</p>
        </div>
        <div className="space-y-3">
          <section aria-labelledby="agenda-methodology" className="rounded-lg border border-[#CAD4E4] bg-white p-5 shadow-[0_3px_14px_rgba(31,52,88,0.07)]">
            <div className="flex items-start gap-3">
              <span className="rounded-md bg-[#E8EEFB] p-2 text-[#0037B0]"><Info className="h-5 w-5" aria-hidden="true" /></span>
              <div className="min-w-0">
                <h2 id="agenda-methodology" className="font-display text-lg font-black">Built from a national survey</h2>
                {agenda ? <>
                  <p className="mt-1 text-sm leading-5 text-[#5B677B]"><strong className="text-[#25334B]">{agenda.methodology.sample_size.toLocaleString()} U.S. adults</strong><br />{formatSurveyDates(agenda.methodology.survey_start, agenda.methodology.survey_end)}</p>
                  <button type="button" onClick={() => setMethodologyOpen((value) => !value)} aria-expanded={methodologyOpen} className="mt-3 inline-flex items-center gap-1 text-sm font-black text-[#0037B0] hover:underline focus:outline-none focus-visible:ring-4 focus-visible:ring-blue-200">
                    How the ranking works <ChevronDown className={`h-4 w-4 transition ${methodologyOpen ? 'rotate-180' : ''}`} aria-hidden="true" />
                  </button>
                  {methodologyOpen && <p className="mt-3 border-t border-[#E3E8F0] pt-3 text-xs leading-5 text-[#667288]">Percentages show the share who named an issue among up to five responses. They are not WTP votes and do not add up to 100%.</p>}
                </> : !error && <p className="mt-2 text-sm font-semibold text-[#667288]">Loading public priorities.</p>}
              </div>
            </div>
          </section>
          <button type="button" onClick={openChatAgent} className="group flex w-full items-center justify-between rounded-lg bg-[#0037B0] p-5 text-left text-white shadow-[0_3px_14px_rgba(0,55,176,0.18)] transition hover:bg-[#002E94] focus:outline-none focus-visible:ring-4 focus-visible:ring-blue-200">
            <span>
              <span className="block font-mono text-[10px] font-black uppercase tracking-[.16em] text-blue-200">Civic Guide</span>
              <span className="mt-1 block font-display text-lg font-black">Not sure where to begin?</span>
              <span className="mt-1 block text-sm text-blue-100">Ask what an issue means or what you can do.</span>
            </span>
            <ArrowRight className="h-5 w-5 shrink-0 transition group-hover:translate-x-1" aria-hidden="true" />
          </button>
        </div>
      </div>
    </section>

    <div className="mx-auto max-w-6xl px-4 py-7 sm:px-6 md:py-10">
      {error && <p role="alert" className="rounded-lg border border-amber-300 bg-amber-50 p-4 text-sm text-amber-950">{error}</p>}
      {agenda && <AgendaPreferenceQuiz items={quizItems} />}
      {!isFiltering && <section aria-labelledby="featured-priorities">
        <div className="flex items-end justify-between gap-4">
          <div><p className="font-mono text-[11px] font-black uppercase tracking-[.16em] text-[#667288]">Highest-ranked priorities</p><h2 id="featured-priorities" className="mt-1 font-display text-2xl font-black sm:text-3xl">The top three</h2></div>
          {agenda && <span className="font-mono text-xs font-bold text-[#667288]">{agenda.total} issues total</span>}
        </div>
        <div className="mt-5 grid gap-4 lg:grid-cols-3">
          {!agenda && !error && [1, 2, 3].map((item) => <div key={item} className="h-80 animate-pulse rounded-lg border border-[#D8DFEA] bg-white" />)}
          {featuredItems.map((item) => <FeaturedIssueCard key={item.slug} item={item} />)}
        </div>
      </section>}

      {agenda && !isFiltering && matchingAdditionalItems.length > 0 && <section aria-labelledby="additional-agendas" className="mt-10">
        <p className="font-mono text-[11px] font-black uppercase tracking-[.16em] text-[#0037B0]">Beyond the survey ranking</p>
        <h2 id="additional-agendas" className="mt-1 font-display text-2xl font-black sm:text-3xl">Community-added agendas</h2>
        <p className="mt-2 max-w-3xl text-sm leading-6 text-[#667288]">These agendas are available for posts, videos, legislation, and action, but are shown separately because they were not part of the AP-NORC survey ranking.</p>
        <div className="mt-5 grid gap-4 md:grid-cols-2">
          {matchingAdditionalItems.map((item) => <AdditionalAgendaCard key={item.slug} item={item} />)}
        </div>
      </section>}

      <section aria-labelledby="all-priorities" className={isFiltering ? '' : 'mt-10'}>
        <div className="rounded-lg border border-[#D8DFEA] bg-white p-4 sm:p-5">
          <div className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
            <div><p className="font-mono text-[11px] font-black uppercase tracking-[.16em] text-[#667288]">Explore the agenda</p><h2 id="all-priorities" className="mt-1 font-display text-2xl font-black">{isFiltering ? 'Matching priorities' : 'All priorities'}</h2></div>
            <label className="relative block lg:w-80">
              <span className="sr-only">Search priorities</span>
              <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[#667288]" aria-hidden="true" />
              <input value={query} onChange={(event) => setQuery(event.target.value)} type="search" placeholder="Search priorities" className="min-h-11 w-full rounded-md border border-[#C6D0E0] bg-[#F9FAFD] pl-10 pr-9 text-sm text-[#182337] outline-none transition placeholder:text-[#7B879A] focus:border-[#0037B0] focus:ring-4 focus:ring-blue-100" />
              {query && <button type="button" onClick={() => setQuery('')} aria-label="Clear search" className="absolute right-2 top-1/2 -translate-y-1/2 rounded p-1 text-[#667288] hover:bg-[#E9EEF8]"><X className="h-4 w-4" /></button>}
            </label>
          </div>
          <div className="mt-4 flex gap-2 overflow-x-auto pb-1" aria-label="Filter agenda priorities">
            {filterOptions.map((filter) => <button key={filter.id} type="button" onClick={() => setActiveFilter(filter.id)} aria-pressed={activeFilter === filter.id} className={`min-h-10 shrink-0 rounded-full border px-4 text-xs font-black transition focus:outline-none focus-visible:ring-4 focus-visible:ring-blue-200 ${activeFilter === filter.id ? 'border-[#0037B0] bg-[#0037B0] text-white' : 'border-[#C6D0E0] bg-white text-[#40506A] hover:border-[#8091AD]'}`}>{filter.label}</button>)}
          </div>
        </div>
        <p className="mt-4 font-mono text-xs font-bold text-[#667288]" aria-live="polite">{isFiltering ? `${resultCount} ${resultCount === 1 ? 'agenda item' : 'agenda items'} found` : `Ranks 4-${agenda?.total || 20}`}</p>
        <div className="mt-3 space-y-3">
          {!agenda && !error && [1, 2, 3, 4].map((item) => <div key={item} className="h-36 animate-pulse rounded-lg border border-[#D8DFEA] bg-white md:h-28" />)}
          {listItems.map((item) => <RankedIssueRow key={item.slug} item={item} />)}
        </div>
        {agenda && listItems.length === 0 && matchingAdditionalItems.length === 0 && <div className="mt-4 rounded-lg border border-dashed border-[#B8C4D7] bg-white p-8 text-center">
          <h3 className="font-display text-xl font-black">No priorities match that search.</h3><p className="mt-2 text-sm text-[#667288]">Try another phrase or return to the full agenda.</p>
          <button type="button" onClick={clearFilters} className="mt-4 min-h-11 rounded-md bg-[#0037B0] px-5 text-sm font-black text-white focus:outline-none focus-visible:ring-4 focus-visible:ring-blue-200">Show all priorities</button>
        </div>}
      </section>

      {agenda && isFiltering && matchingAdditionalItems.length > 0 && <section aria-labelledby="additional-agendas" className="mt-10">
        <p className="font-mono text-[11px] font-black uppercase tracking-[.16em] text-[#0037B0]">Beyond the survey ranking</p>
        <h2 id="additional-agendas" className="mt-1 font-display text-2xl font-black sm:text-3xl">Matching community-added agendas</h2>
        <p className="mt-2 max-w-3xl text-sm leading-6 text-[#667288]">These agendas are available for posts, videos, legislation, and action, but are shown separately because they were not part of the AP-NORC survey ranking.</p>
        <div className="mt-5 grid gap-4 md:grid-cols-2">
          {matchingAdditionalItems.map((item) => <AdditionalAgendaCard key={item.slug} item={item} />)}
        </div>
      </section>}

      {proposals.length > 0 && !isFiltering && <section aria-labelledby="proposed-agendas" className="mt-10">
        <p className="font-mono text-[11px] font-black uppercase tracking-[.16em] text-[#A16207]">Introduced by users</p>
        <h2 id="proposed-agendas" className="mt-1 font-display text-2xl font-black sm:text-3xl">Proposed agendas</h2>
        <p className="mt-2 max-w-3xl text-sm leading-6 text-[#667288]">Support a new civic topic while it awaits review. Similar proposals may be combined before becoming permanent Community-added agendas.</p>
        <div className="mt-5 grid gap-4 md:grid-cols-2">
          {proposals.map((proposal) => <Link key={proposal.id} to={`/agenda/proposals/${proposal.slug}`} className="group rounded-lg border border-[#E2C875] bg-[#FFFDF3] p-5 shadow-[0_2px_10px_rgba(31,52,88,0.05)] transition hover:-translate-y-0.5 hover:border-[#C79A19] hover:shadow-[0_8px_22px_rgba(31,52,88,0.1)]">
            <div className="flex items-center justify-between gap-3"><span className="rounded-full bg-[#F5B800]/20 px-3 py-1 font-mono text-[10px] font-black uppercase tracking-[.12em] text-[#7A5200]">Community proposal</span><span className="text-sm font-black text-[#7A5200]">{proposal.support_count} {proposal.support_count === 1 ? 'supporter' : 'supporters'}</span></div>
            <h3 className="mt-4 font-display text-xl font-black text-[#182337] group-hover:text-[#0037B0]">{proposal.title}</h3>
            <p className="mt-2 line-clamp-3 text-sm leading-6 text-[#5B677B]">{proposal.summary}</p>
            <span className="mt-4 inline-flex items-center gap-1 text-sm font-black text-[#0037B0]">View and support <ArrowRight className="h-4 w-4" /></span>
          </Link>)}
        </div>
      </section>}
      {agenda && <section id="how-ranking-works" aria-labelledby="ranking-title" className="mt-10 scroll-mt-24 rounded-lg border border-[#D8DFEA] bg-[#EEF3FB] p-5 sm:p-7">
        <p className="font-mono text-[11px] font-black uppercase tracking-[.16em] text-[#0037B0]">Transparent methodology</p><h2 id="ranking-title" className="mt-1 font-display text-2xl font-black">How this ranking works</h2>
        <div className="mt-4 grid gap-5 text-sm leading-6 text-[#536078] md:grid-cols-2">
          <ul className="list-disc space-y-2 pl-5"><li>Respondents could name up to five priorities.</li><li>Percentages are the share who named each issue, not WTP votes.</li><li>Because people could name several issues, the percentages do not sum to 100%.</li></ul>
          <div><p>{agenda.methodology.description} The sampling margin is +/-{agenda.methodology.margin_of_error_points.toFixed(1)} points. {agenda.methodology.tie_break}</p><a href={agenda.methodology.source_url} target="_blank" rel="noreferrer" className="mt-3 inline-flex min-h-10 items-center gap-1.5 font-black text-[#0037B0] hover:underline focus:outline-none focus-visible:ring-4 focus-visible:ring-blue-200">View {agenda.methodology.publisher} source <ExternalLink className="h-4 w-4" aria-hidden="true" /></a></div>
        </div>
      </section>}
    </div>
  </main>;
}



