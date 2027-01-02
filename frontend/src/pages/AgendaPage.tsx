import { useEffect, useMemo, useState } from 'react';
import { ArrowRight, Check, ChevronDown, Info, Landmark, Newspaper, Plus, Search, X, Zap } from 'lucide-react';
import { Link, useLocation, useNavigate } from 'react-router-dom';

import { fetchAgendaProposals, type AgendaProposal } from '../api/civic';
import { fetchIssueAgenda, updateAgendaImportance, type AgendaTopic, type IssueAgenda } from '../api/issues';
import AgendaPreferenceQuiz from '../components/AgendaPreferenceQuiz';
import PostComposerModal from '../components/PostComposerModal';

type AgendaFilter = 'all' | 'economy' | 'health' | 'governance';
type ImportanceChoice = 'yes' | 'no';

const filterOptions: Array<{ id: AgendaFilter; label: string }> = [
  { id: 'all', label: 'All topics' },
  { id: 'economy', label: 'Economy & costs' },
  { id: 'health', label: 'Health & well-being' },
  { id: 'governance', label: 'Government & society' },
];

const categoryFor = (item: Pick<AgendaTopic, 'slug' | 'title'>): Exclude<AgendaFilter, 'all'> => {
  const value = `${item.slug} ${item.title}`.toLowerCase();
  if (/health|medicare|medicaid|drug|hunger|poverty|homeless|social-security|environment|climate|cannabis|hemp/.test(value)) return 'health';
  if (/econom|inflation|cost|housing|rent|education|student|job|employment|tax|food|budget|debt|wage|trade|tariff/.test(value)) return 'economy';
  return 'governance';
};

const categoryLabel = (item: Pick<AgendaTopic, 'slug' | 'title'>) => filterOptions.find((option) => option.id === categoryFor(item))?.label || 'Government & society';

const rankStyle = (rank: number) => rank === 1
  ? 'border-[#F5B800] bg-[#F5B800]/15 text-[#F5B800]'
  : 'border-[#33425A] bg-[#142033] text-white';

function IssueActions({ item }: { item: Pick<AgendaTopic, 'slug' | 'title'> }) {
  const shared = 'min-h-11 min-w-0 px-2 text-[11px] md:min-h-9';
  return <div className="relative z-10 grid w-full grid-cols-3 gap-2" aria-label={`${item.title} actions`}>
    <Link to={`/?issue=${encodeURIComponent(item.slug)}`} aria-label={`${item.title} feed`} className={`${shared} inline-flex items-center justify-center gap-1.5 rounded-md border border-[#33425A] bg-[#101B2C] font-bold text-[#D8E2F2] transition hover:border-[#46A6FF] hover:text-white`}><Newspaper className="h-4 w-4" aria-hidden="true" /> Feed</Link>
    <Link to={`/issues/${item.slug}#legislation`} aria-label={`${item.title} bills`} className={`${shared} inline-flex items-center justify-center gap-1.5 rounded-md border border-[#33425A] bg-[#101B2C] font-bold text-[#D8E2F2] transition hover:border-[#46A6FF] hover:text-white`}><Landmark className="h-4 w-4" aria-hidden="true" /> Bills</Link>
    <Link to={`/act?target_type=issue&target_id=${item.slug}`} aria-label={`Act on ${item.title}`} className={`${shared} inline-flex items-center justify-center gap-1.5 rounded-md bg-[#F5B800] font-black text-[#111827] transition hover:bg-[#FFD34D]`}><Zap className="h-4 w-4" aria-hidden="true" /> ACT</Link>
  </div>;
}

function AgendaCard({ item, busy, notice, onAnswer }: { item: AgendaTopic; busy: boolean; notice?: string; onAnswer: (choice: ImportanceChoice) => void }) {
  const rank = item.agenda_number || 1;
  return <article className="group relative rounded-lg border border-[#293A55] bg-[#111C2D] p-4 shadow-[0_5px_20px_rgba(0,0,0,.18)] sm:p-5">
    <Link to={`/issues/${item.slug}`} aria-label={`Open ${item.title} issue page`} className="absolute inset-0 rounded-lg outline-none focus-visible:ring-4 focus-visible:ring-yellow-300/40" />
    <div className="grid grid-cols-[3rem_minmax(0,1fr)] gap-x-3 gap-y-4 md:grid-cols-[3.25rem_minmax(0,1fr)_auto] md:items-start md:gap-4">
      <span className={`inline-flex h-10 w-12 items-center justify-center rounded-md border font-mono text-sm font-black ${rankStyle(rank)}`} aria-label={`Agenda rank ${rank}`}>#{rank}</span>
      <div className="contents min-w-0 md:block">
        <div className="min-w-0 flex flex-wrap items-center gap-2"><h3 className="font-display text-xl font-black leading-tight text-white">{item.title}</h3><span className="rounded-full border border-[#2D528A] bg-[#153052] px-2 py-0.5 text-[10px] font-black text-[#65B5FF]">{categoryLabel(item)}</span></div>
        <p className="col-span-2 mt-1 text-sm leading-5 text-[#AFC0D8]">{item.summary || 'Posts, videos, bills, evidence, and action connected to this topic.'}</p>
        <div className="relative z-10 col-span-2 mt-4"><IssueActions item={item} /></div>
      </div>
      <div className="relative z-10 col-span-2 min-w-0 text-center md:col-span-1 md:min-w-[13.5rem] md:text-right">
        <p className="font-mono text-sm font-black"><span aria-label={`${item.yes_count || 0} yes responses`} className="text-[#22C55E]">{(item.yes_count || 0).toLocaleString()} Yes</span><span className="mx-2 text-[#52637B]">·</span><span aria-label={`${item.no_count || 0} no responses`} className="text-[#EF4444]">{(item.no_count || 0).toLocaleString()} No</span></p>
        <p className="mt-1 text-[11px] font-bold uppercase tracking-wide text-[#7F91A9]">Is this important to you?</p>
        <div className="mt-2 grid grid-cols-2 gap-2 md:flex md:justify-end">
          <button type="button" disabled={busy} onClick={() => onAnswer('yes')} aria-pressed={item.viewer_choice === 'yes'} className={`min-h-11 w-full rounded-md px-4 text-xs font-black transition disabled:opacity-60 md:min-h-10 md:w-auto ${item.viewer_choice === 'yes' ? 'bg-[#22C55E] text-[#07150B]' : 'border border-[#22C55E] bg-transparent text-[#4ADE80] hover:bg-[#22C55E]/10'}`}>{item.viewer_choice === 'yes' && <Check className="mr-1 inline h-4 w-4" />} Yes</button>
          <button type="button" disabled={busy} onClick={() => onAnswer('no')} aria-pressed={item.viewer_choice === 'no'} className={`min-h-11 w-full rounded-md px-4 text-xs font-black transition disabled:opacity-60 md:min-h-10 md:w-auto ${item.viewer_choice === 'no' ? 'bg-[#EF4444] text-white' : 'border border-[#EF4444] bg-transparent text-[#F87171] hover:bg-[#EF4444]/10'}`}>{item.viewer_choice === 'no' && <Check className="mr-1 inline h-4 w-4" />} No</button>
        </div>
        {notice && <p role="status" className="mt-2 text-xs font-semibold text-[#F7CE56]">{notice.startsWith('Sign in') ? <Link to="/login" className="underline">Sign in to answer.</Link> : notice}</p>}
      </div>
    </div>
    <Link to={`/issues/${item.slug}`} className="relative z-10 mt-4 inline-flex w-full items-center gap-1 border-t border-[#293A55] pt-4 text-xs font-black text-[#55B2FF] hover:underline md:w-auto md:border-t-0 md:pt-0">View full issue <ArrowRight className="h-3.5 w-3.5" /></Link>
  </article>;
}

export default function AgendaPage() {
  const location = useLocation();
  const navigate = useNavigate();
  const [agenda, setAgenda] = useState<IssueAgenda | null>(null);
  const [error, setError] = useState('');
  const [query, setQuery] = useState('');
  const [activeFilter, setActiveFilter] = useState<AgendaFilter>('all');
  const [selectedTopic, setSelectedTopic] = useState('all');
  const [rankingOpen, setRankingOpen] = useState(false);
  const [proposals, setProposals] = useState<AgendaProposal[]>([]);
  const [responseBusy, setResponseBusy] = useState<string | null>(null);
  const [responseNotices, setResponseNotices] = useState<Record<string, string>>({});
  const [composerOpen, setComposerOpen] = useState(() => new URLSearchParams(location.search).get('compose') === 'agenda');

  useEffect(() => { let active = true; fetchIssueAgenda().then((value) => active && setAgenda(value)).catch(() => active && setError('The People’s Agenda is temporarily unavailable.')); return () => { active = false; }; }, []);
  useEffect(() => { let active = true; fetchAgendaProposals('proposed').then((value) => active && setProposals(value.items)).catch(() => active && setProposals([])); return () => { active = false; }; }, []);
  useEffect(() => { if (new URLSearchParams(location.search).get('compose') === 'agenda') setComposerOpen(true); }, [location.search]);

  const normalizedQuery = query.trim().toLowerCase();
  const matchingTopics = useMemo(() => (agenda?.items || []).filter((item) => (selectedTopic === 'all' || item.slug === selectedTopic) && (activeFilter === 'all' || categoryFor(item) === activeFilter) && (!normalizedQuery || `${item.title} ${item.summary || ''}`.toLowerCase().includes(normalizedQuery))), [agenda, activeFilter, normalizedQuery, selectedTopic]);
  const topicCount = agenda?.items.length || 0;
  const quizItems = useMemo(() => (agenda?.items || []).map((item, index) => ({ rank: item.agenda_number || index + 1, slug: item.slug, title: item.title, summary: item.summary, evidence_note: null })), [agenda]);

  const recordResponse = async (slug: string, choice: ImportanceChoice) => {
    setResponseBusy(slug);
    setResponseNotices((value) => ({ ...value, [slug]: '' }));
    try {
      const result = await updateAgendaImportance(slug, choice);
      setAgenda((current) => {
        if (!current) return current;
        const updated = current.items.map((item) => item.slug === slug ? { ...item, ...result } : item);
        const priorOrder = new Map(updated.map((item, index) => [item.slug, index]));
        updated.sort((a, b) => (b.yes_count || 0) - (a.yes_count || 0) || (priorOrder.get(a.slug) || 0) - (priorOrder.get(b.slug) || 0));
        return { ...current, items: updated.map((item, index) => ({ ...item, agenda_number: index + 1 })) };
      });
      setResponseNotices((value) => ({ ...value, [slug]: 'Your answer was recorded.' }));
    } catch (caught) {
      const message = caught instanceof Error ? caught.message : '';
      setResponseNotices((value) => ({ ...value, [slug]: /auth|sign in/i.test(message) ? 'Sign in to answer.' : 'Your answer could not be saved.' }));
    } finally { setResponseBusy(null); }
  };

  const closeComposer = () => {
    setComposerOpen(false);
    if (new URLSearchParams(location.search).get('compose') === 'agenda') navigate('/agenda', { replace: true });
  };

  return <><main id="main-content" className="modern-theme-page min-h-screen bg-[#070C12] pb-32 text-white md:pb-20">
    <section className="border-b border-[#1E2B3E] bg-[#0B111A] px-4 py-8 sm:px-6"><div className="mx-auto max-w-6xl"><p className="font-mono text-xs font-black uppercase tracking-[.18em] text-[#F5B800]">We the people / The People’s Agenda</p><h1 className="mt-2 font-display text-4xl font-black tracking-tight sm:text-5xl">What should government work on?</h1><p className="mt-3 max-w-3xl text-base font-semibold leading-7 text-[#D6E1EF]">Real priorities, ranked by the people who use WeThePeople.</p><p className="mt-2 max-w-3xl text-sm leading-6 text-[#AFC0D8]">Every signed-in member can answer Yes or No for each topic. Topics with the most Yes responses rise to the top.</p>{agenda && <div className="mt-6"><AgendaPreferenceQuiz items={quizItems} /></div>}</div></section>

    <div className="mx-auto max-w-6xl px-4 py-8 sm:px-6">
      {error && <p role="alert" className="rounded-lg border border-amber-500/50 bg-amber-500/10 p-4 text-sm text-amber-100">{error}</p>}
      <section aria-labelledby="peoples-agenda">
        <div className="mb-3 flex justify-end"><button type="button" onClick={() => setComposerOpen(true)} className="inline-flex min-h-11 items-center justify-center gap-2 rounded-lg bg-[#F5B800] px-4 text-sm font-black text-[#111827] transition hover:bg-[#FFD34D]"><Plus className="h-4 w-4" aria-hidden="true" />Add an agenda</button></div>
        <div className="flex flex-wrap items-end justify-between gap-3 border-b border-[#223047] pb-3"><div><p className="font-mono text-[11px] font-black uppercase tracking-[.16em] text-[#F5B800]">Unified ranking</p><h2 id="peoples-agenda" className="mt-1 font-display text-2xl font-black sm:text-3xl">The People’s Agenda</h2><p className="mt-2 max-w-3xl text-sm text-[#93A4BB]">All topics are ranked together by Yes responses. New approved topics join this same list.</p></div><span className="font-mono text-xs font-bold text-[#8EA0B8]">{topicCount} topics · #1–#{topicCount}</span></div>

        <div className="mt-4 rounded-lg border border-[#293A55] bg-[#111C2D] p-4">
          <label className="relative block"><span className="sr-only">Search agenda topics</span><Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[#8EA0B8]" aria-hidden="true" /><input value={query} onChange={(event) => setQuery(event.target.value)} type="search" placeholder="Search agenda topics" className="min-h-11 w-full rounded-md border border-[#33425A] bg-[#162237] pl-10 pr-9 text-sm text-white outline-none placeholder:text-[#8393AA] focus:border-[#55B2FF]" />{query && <button type="button" onClick={() => setQuery('')} aria-label="Clear search" className="absolute right-2 top-1/2 -translate-y-1/2 rounded p-1 text-[#AFC0D8] hover:bg-white/5"><X className="h-4 w-4" /></button>}</label>
          <label className="relative mt-3 block sm:hidden"><span className="sr-only">Choose agenda topic</span><select value={selectedTopic} onChange={(event) => setSelectedTopic(event.target.value)} className="min-h-11 w-full appearance-none rounded-lg border border-[#3B4B63] bg-[#162237] px-4 pr-10 text-sm font-black text-white outline-none focus:border-[#55B2FF]"><option value="all">{'All ' + topicCount + ' topics'}</option>{(agenda?.items || []).map((item) => <option key={item.slug} value={item.slug}>#{item.agenda_number || 1} {item.title}</option>)}</select><ChevronDown className="pointer-events-none absolute right-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[#8EA0B8]" aria-hidden="true" /></label>
          <div className="mt-3 hidden flex-wrap gap-2 sm:flex" aria-label="Filter agenda topics">{filterOptions.map((filter) => <button key={filter.id} type="button" onClick={() => setActiveFilter(filter.id)} aria-pressed={activeFilter === filter.id} className={'min-h-10 min-w-0 rounded-full border px-4 text-xs font-black transition ' + (activeFilter === filter.id ? 'border-[#F5B800] bg-[#F5B800] text-[#111827]' : 'border-[#3B4B63] text-[#C5D1E2] hover:border-[#7185A2]')}>{filter.label}</button>)}</div>
        </div>
        <div className="mt-4 flex justify-between font-mono text-xs font-bold text-[#8EA0B8]"><span>{normalizedQuery || activeFilter !== 'all' || selectedTopic !== 'all' ? `${matchingTopics.length} ${matchingTopics.length === 1 ? 'topic' : 'topics'} found` : 'Ranked by Yes responses'}</span><span>{topicCount} topics</span></div>
        <div className="mt-3 space-y-3">{!agenda && !error && [1, 2, 3, 4].map((item) => <div key={item} className="h-40 animate-pulse rounded-lg border border-[#293A55] bg-[#111C2D]" />)}{matchingTopics.map((item) => <AgendaCard key={item.slug} item={item} busy={responseBusy === item.slug} notice={responseNotices[item.slug]} onAnswer={(choice) => recordResponse(item.slug, choice)} />)}</div>
      </section>

      {proposals.length > 0 && !normalizedQuery && activeFilter === 'all' && selectedTopic === 'all' && <section aria-labelledby="proposed-agendas" className="mt-10"><p className="font-mono text-[11px] font-black uppercase tracking-[.16em] text-[#F5B800]">Introduced by users</p><h2 id="proposed-agendas" className="mt-1 font-display text-2xl font-black sm:text-3xl">Proposed agenda topics</h2><div className="mt-4 space-y-3">{proposals.map((proposal) => <Link key={proposal.id} to={`/agenda/proposals/${proposal.slug}`} className="group block rounded-lg border border-[#55471D] bg-[#1C1A10] p-5 transition hover:border-[#F5B800]"><div className="flex flex-wrap items-center justify-between gap-3"><span className="rounded-full bg-[#F5B800]/15 px-3 py-1 font-mono text-[10px] font-black uppercase tracking-[.12em] text-[#F5B800]">Member proposal</span><span className="text-sm font-black text-[#F7CE56]">{proposal.support_count} {proposal.support_count === 1 ? 'supporter' : 'supporters'}</span></div><h3 className="mt-3 font-display text-xl font-black text-white group-hover:text-[#F5B800]">{proposal.title}</h3><p className="mt-1 text-sm leading-6 text-[#AFC0D8]">{proposal.summary}</p></Link>)}</div></section>}

      {agenda && <section aria-labelledby="ranking-title" className="mt-10 rounded-lg border border-[#293A55] bg-[#111C2D] p-5"><button type="button" onClick={() => setRankingOpen((value) => !value)} aria-expanded={rankingOpen} className="flex w-full items-center justify-between gap-4 text-left"><span><span className="font-mono text-[11px] font-black uppercase tracking-[.16em] text-[#55B2FF]">Transparent rules</span><span id="ranking-title" className="mt-1 block font-display text-xl font-black">How ranking works</span></span><ChevronDown className={`h-5 w-5 transition ${rankingOpen ? 'rotate-180' : ''}`} /></button>{rankingOpen && <div className="mt-4 border-t border-[#293A55] pt-4 text-sm leading-6 text-[#AFC0D8]"><p><Info className="mr-2 inline h-4 w-4" />Each signed-in member gets one Yes or No response per topic and may change it at any time.</p><p className="mt-3">Topics are ranked by total Yes responses, highest first. No responses remain visible for context but do not increase rank.</p><p className="mt-3">New approved topics join this same list and move as member responses change.</p></div>}</section>}
    </div>
  </main>{composerOpen && <PostComposerModal open initialAction="agenda" onClose={closeComposer} onPublished={(_, __, proposalSlug) => { setComposerOpen(false); if (proposalSlug) navigate(`/agenda/proposals/${encodeURIComponent(proposalSlug)}`); }} />}</>;
}
