import { useEffect, useMemo, useState } from 'react';
import { ArrowLeft, ChevronDown, ChevronRight, ExternalLink, Filter, RotateCcw, Search, ShieldCheck, Target, UserRound } from 'lucide-react';
import { Link, useParams, useSearchParams } from 'react-router-dom';
import {
  fetchCandidatePromises,
  fetchPromisePublicRecord,
  fetchPromiseCandidates,
  PromiseCandidate,
  PromiseItem,
  PromisePublicRecordData,
} from '../api/civic';
import PromisePublicRecord from '../components/PromisePublicRecord';
import { PoliticsSectorHeader } from '../components/SectorHeader';
import { matchPromiseEvidence } from '../lib/promiseEvidence';
import { getPromiseCoverage, promiseSourceType } from '../lib/promiseCoverage';
import CandidatePromisesWorkspace from './CandidatePromisesWorkspace';

const STATUS_META: Record<string, { label: string; classes: string }> = {
  pending: { label: 'Documented', classes: 'border-slate-500/35 bg-slate-500/10 text-slate-300' },
  in_progress: { label: 'In progress', classes: 'border-blue-400/35 bg-blue-400/10 text-blue-200' },
  partially_fulfilled: { label: 'Partially kept', classes: 'border-amber-400/35 bg-amber-400/10 text-amber-200' },
  fulfilled: { label: 'Kept', classes: 'border-emerald-400/35 bg-emerald-400/10 text-emerald-200' },
  broken: { label: 'Broken', classes: 'border-red-400/35 bg-red-400/10 text-red-200' },
  retired: { label: 'Retired', classes: 'border-slate-500/35 bg-slate-500/10 text-slate-300' },
};

function candidatePath(personId: string) {
  return `/promises/${encodeURIComponent(personId)}`;
}

function partyLabel(party: string | null) {
  return party === 'D' ? 'Democrat' : party === 'R' ? 'Republican' : party === 'I' ? 'Independent' : party || 'Party unavailable';
}

function CandidateAvatar({ candidate, large = false }: { candidate: PromiseCandidate; large?: boolean }) {
  const size = large ? 'h-20 w-20' : 'h-14 w-14';
  if (candidate.photo_url) {
    return <img src={candidate.photo_url} alt="" className={`${size} shrink-0 rounded-2xl object-cover ring-1 ring-white/15`} />;
  }
  return <span className={`${size} grid shrink-0 place-items-center rounded-2xl bg-white/[.06] text-slate-400 ring-1 ring-white/10`}><UserRound className={large ? 'h-9 w-9' : 'h-6 w-6'} /></span>;
}

type CandidateSort = 'commitments' | 'az' | 'za';

const DIRECTORY_PAGE_SIZE = 12;

function partyDot(party: string | null) {
  return party === 'D' ? 'bg-[#60A5FA]' : party === 'R' ? 'bg-[#F87171]' : 'bg-[#C084FC]';
}

function StitchCandidateDirectory() {
  const [searchParams] = useSearchParams();
  const requestedSearch = searchParams.get('search')?.trim() || '';
  const [search, setSearch] = useState(requestedSearch);
  const [state, setState] = useState('');
  const [party, setParty] = useState('');
  const [chamber, setChamber] = useState('');
  const [sourcedOnly, setSourcedOnly] = useState(false);
  const [sort, setSort] = useState<CandidateSort>('commitments');
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [visibleCount, setVisibleCount] = useState(DIRECTORY_PAGE_SIZE);
  const [candidates, setCandidates] = useState<PromiseCandidate[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    setSearch(requestedSearch);
  }, [requestedSearch]);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError('');
    fetchPromiseCandidates({ limit: 600 })
      .then((response) => {
        if (cancelled) return;
        setCandidates(response.items);
        setTotal(response.total);
      })
      .catch((reason) => { if (!cancelled) setError(reason instanceof Error ? reason.message : 'Promises could not be loaded.'); })
      .finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
  }, []);

  const stateOptions = useMemo(
    () => Array.from(new Set(candidates.map((candidate) => candidate.state).filter((value): value is string => Boolean(value)))).sort(),
    [candidates],
  );
  const evidenceCandidates = useMemo(
    () => candidates
      .filter((candidate) => candidate.promise_counts.total > 0)
      .sort((a, b) => b.promise_counts.total - a.promise_counts.total || a.display_name.localeCompare(b.display_name)),
    [candidates],
  );
  const sourcedCommitments = useMemo(
    () => candidates.reduce((sum, candidate) => sum + candidate.promise_counts.total, 0),
    [candidates],
  );
  const filteredCandidates = useMemo(() => {
    const query = search.trim().toLowerCase();
    const filtered = candidates.filter((candidate) => {
      if (query && !candidate.display_name.toLowerCase().includes(query)) return false;
      if (state && candidate.state !== state) return false;
      if (party && candidate.party !== party) return false;
      if (chamber && candidate.chamber.toLowerCase() !== chamber) return false;
      if (sourcedOnly && candidate.promise_counts.total === 0) return false;
      return true;
    });
    return filtered.sort((a, b) => {
      if (sort === 'az') return a.display_name.localeCompare(b.display_name);
      if (sort === 'za') return b.display_name.localeCompare(a.display_name);
      return b.promise_counts.total - a.promise_counts.total || a.display_name.localeCompare(b.display_name);
    });
  }, [candidates, chamber, party, search, sort, sourcedOnly, state]);

  useEffect(() => { setVisibleCount(DIRECTORY_PAGE_SIZE); }, [search, state, party, chamber, sourcedOnly, sort]);

  const clearFilters = () => {
    setSearch('');
    setState('');
    setParty('');
    setChamber('');
    setSourcedOnly(false);
    setSort('commitments');
    setFiltersOpen(false);
  };
  const hasActiveFilters = Boolean(search || state || party || chamber || sourcedOnly || sort !== 'commitments');
  const visibleCandidates = filteredCandidates.slice(0, visibleCount);
  const inputClasses = 'min-h-11 w-full rounded-lg border border-[#26324B] bg-[#0E1525] px-3 text-sm text-slate-100 outline-none transition focus:border-[#F5C438] focus:ring-2 focus:ring-[#F5C438]/30';

  return <main id="main-content" className="modern-theme-page min-h-screen bg-[#080D1A] pb-32 text-slate-100">
    <section className="border-b border-[#26324B] bg-[#0E1525]">
      <div className="mx-auto max-w-7xl px-4 py-7 sm:px-6 sm:py-9">
        <div className="grid gap-6 lg:grid-cols-12 lg:items-end">
          <div className="lg:col-span-7">
            <div className="flex items-center gap-2 text-[11px] font-black uppercase tracking-[.2em] text-[#F5C438]"><Target className="h-4 w-4" />Public accountability</div>
            <h1 className="mt-3 text-3xl font-black tracking-[-.04em] text-white sm:text-5xl">Public promises &amp; source evidence</h1>
            <p className="mt-3 max-w-3xl text-sm leading-6 text-slate-300 sm:text-base">See what elected officials publicly promised, inspect the original source, and follow what happened next.</p>
          </div>
          <div className="grid grid-cols-3 gap-2 lg:col-span-5 sm:gap-3">
            <div className="rounded-xl border border-[#26324B] bg-[#141D30] p-3 sm:p-4"><strong className="block text-xl tabular-nums text-white sm:text-2xl">{loading ? '-' : total.toLocaleString()}</strong><span className="mt-1 block text-[11px] font-bold text-slate-400 sm:text-xs">Officials tracked</span></div>
            <div className="rounded-xl border border-[#26324B] bg-[#141D30] p-3 sm:p-4"><strong className="block text-xl tabular-nums text-[#25BFAD] sm:text-2xl">{loading ? '-' : evidenceCandidates.length.toLocaleString()}</strong><span className="mt-1 block text-[11px] font-bold text-slate-400 sm:text-xs">With evidence</span></div>
            <div className="rounded-xl border border-[#26324B] bg-[#141D30] p-3 sm:p-4"><strong className="block text-xl tabular-nums text-[#F5C438] sm:text-2xl">{loading ? '-' : sourcedCommitments.toLocaleString()}</strong><span className="mt-1 block text-[11px] font-bold text-slate-400 sm:text-xs">Sourced pledges</span></div>
          </div>
        </div>
        <div className="mt-5 flex items-start gap-3 rounded-xl border border-[#26324B] bg-[#141D30] p-3 text-sm leading-6 text-slate-300 sm:p-4"><ShieldCheck className="mt-0.5 h-5 w-5 shrink-0 text-[#4D8EFF]" /><span><strong className="text-white">Methodology:</strong> Official campaign platforms are used for campaign promises; congressional pages are recorded separately as current policy commitments. Only specific, measurable statements are scored <strong className="text-[#25BFAD]">Kept</strong> or <strong className="text-[#FF897D]">Broken</strong>.</span></div>
      </div>
    </section>

    <div className="mx-auto max-w-7xl px-4 sm:px-6">
      {!loading && evidenceCandidates.length > 0 && <section aria-labelledby="evidence-heading" className="border-b border-[#26324B] py-7 sm:py-8">
        <div className="mb-4 flex flex-wrap items-end justify-between gap-3"><div><h2 id="evidence-heading" className="text-xl font-black text-white sm:text-2xl">Promises with evidence</h2><p className="mt-1 text-sm text-slate-400">Officials with sourced policy commitments ready to inspect.</p></div><button type="button" onClick={() => setSourcedOnly(true)} className="inline-flex min-h-9 items-center gap-2 rounded-full border border-[#25BFAD]/45 bg-[#003731] px-3 text-xs font-black text-[#B4FFF1]"><ShieldCheck className="h-4 w-4" />Filter to sourced only</button></div>
        <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-4">
          {evidenceCandidates.slice(0, 4).map((candidate) => <article key={candidate.person_id} className="flex h-full flex-col justify-between rounded-xl border border-[#26324B] bg-[#141D30] p-4">
            <div><div className="flex items-start justify-between gap-3"><p className="text-xs font-bold text-slate-400">{candidate.state || '-'} / {candidate.chamber} / {partyLabel(candidate.party)}</p><span className="shrink-0 rounded-full bg-[#003731] px-2 py-1 text-[11px] font-black text-[#B4FFF1]">{candidate.promise_counts.total} sourced</span></div><h3 className="mt-2 text-base font-black text-white">{candidate.display_name}</h3><p className="mt-3 text-sm leading-5 text-slate-300">{candidate.promise_counts.total === 1 ? 'One sourced commitment is ready with its original source and public-record evidence.' : `${candidate.promise_counts.total} sourced commitments are ready with original sources and public-record evidence.`}</p></div>
            <div className="mt-4 flex items-center justify-between gap-2 border-t border-[#26324B] pt-3"><span className="text-xs font-bold text-[#4D8EFF]">Sourced public record</span><Link to={candidatePath(candidate.person_id)} className="inline-flex items-center gap-1 text-xs font-black text-[#F5C438] no-underline">View promises <ChevronRight className="h-4 w-4" /></Link></div>
          </article>)}
        </div>
      </section>}

      <section aria-label="Search and filter candidates" className="sticky top-0 z-20 -mx-4 border-b border-[#26324B] bg-[#080D1A]/95 px-4 py-4 backdrop-blur sm:-mx-6 sm:px-6">
        <div className="flex gap-2">
          <label className="relative min-w-0 flex-1"><span className="sr-only">Search candidates</span><Search className="pointer-events-none absolute left-3 top-3.5 h-4 w-4 text-slate-500" /><input value={search} onChange={(event) => setSearch(event.target.value)} className={`${inputClasses} pl-10`} placeholder="Search candidate name" /></label>
          <button type="button" onClick={() => setFiltersOpen((open) => !open)} aria-expanded={filtersOpen} className="inline-flex min-h-11 items-center gap-2 rounded-lg border border-[#26324B] bg-[#141D30] px-3 text-sm font-black text-white md:hidden"><Filter className="h-4 w-4 text-[#F5C438]" />Filters</button>
        </div>
        <div className={`${filtersOpen ? 'grid' : 'hidden'} mt-3 gap-3 md:grid md:grid-cols-[1fr_1fr_1fr_1.2fr_auto]`}>
          <label><span className="mb-1 block text-xs font-bold text-slate-400">State</span><select value={state} onChange={(event) => setState(event.target.value)} className={inputClasses}><option value="">All states</option>{stateOptions.map((value) => <option key={value} value={value}>{value}</option>)}</select></label>
          <label><span className="mb-1 block text-xs font-bold text-slate-400">Party</span><select value={party} onChange={(event) => setParty(event.target.value)} className={inputClasses}><option value="">All parties</option><option value="D">Democrat</option><option value="R">Republican</option><option value="I">Independent</option></select></label>
          <label><span className="mb-1 block text-xs font-bold text-slate-400">Office</span><select value={chamber} onChange={(event) => setChamber(event.target.value)} className={inputClasses}><option value="">All offices</option><option value="house">House</option><option value="senate">Senate</option></select></label>
          <label><span className="mb-1 block text-xs font-bold text-slate-400">Sort candidates</span><select value={sort} onChange={(event) => setSort(event.target.value as CandidateSort)} className={inputClasses}><option value="commitments">Most commitments</option><option value="az">A-Z</option><option value="za">Z-A</option></select></label>
          <label className="flex min-h-11 cursor-pointer items-center gap-2 self-end rounded-lg border border-[#26324B] bg-[#141D30] px-3 text-xs font-black text-slate-200"><input type="checkbox" checked={sourcedOnly} onChange={(event) => setSourcedOnly(event.target.checked)} className="rounded border-[#64748B] bg-[#0E1525] text-[#F5C438] focus:ring-[#F5C438]" />Has sourced commitments</label>
        </div>
        <div className="mt-3 flex flex-wrap items-center gap-2 md:hidden"><button type="button" onClick={() => setSourcedOnly((value) => !value)} aria-pressed={sourcedOnly} className={`min-h-9 rounded-full border px-3 text-xs font-black ${sourcedOnly ? 'border-[#F5C438] bg-[#3E2E00] text-[#FFDF94]' : 'border-[#26324B] bg-[#141D30] text-slate-200'}`}>Has sourced commitments</button><button type="button" onClick={() => setChamber(chamber === 'senate' ? '' : 'senate')} aria-pressed={chamber === 'senate'} className={`min-h-9 rounded-full border px-3 text-xs font-black ${chamber === 'senate' ? 'border-[#F5C438] bg-[#3E2E00] text-[#FFDF94]' : 'border-[#26324B] bg-[#141D30] text-slate-200'}`}>Senate</button><button type="button" onClick={() => setChamber(chamber === 'house' ? '' : 'house')} aria-pressed={chamber === 'house'} className={`min-h-9 rounded-full border px-3 text-xs font-black ${chamber === 'house' ? 'border-[#F5C438] bg-[#3E2E00] text-[#FFDF94]' : 'border-[#26324B] bg-[#141D30] text-slate-200'}`}>House</button></div>
        <div className="mt-3 flex flex-wrap items-center justify-between gap-2 text-xs text-slate-400"><span>{loading ? 'Loading public records.' : `Showing ${visibleCandidates.length.toLocaleString()} of ${filteredCandidates.length.toLocaleString()} matching candidates`}</span>{hasActiveFilters && <button type="button" onClick={clearFilters} className="inline-flex items-center gap-1 font-black text-[#F5C438]"><RotateCcw className="h-3.5 w-3.5" />Reset filters</button>}</div>
      </section>

      <section aria-labelledby="candidate-directory-heading" className="py-7">
        <div className="mb-4"><h2 id="candidate-directory-heading" className="text-xl font-black text-white sm:text-2xl">All {total.toLocaleString()} candidates</h2><p className="mt-1 text-sm text-slate-400">Candidates with sourced commitments appear first by default.</p></div>
        {error && <p role="alert" className="rounded-xl border border-red-400/25 bg-red-400/10 p-4 text-sm text-red-200">{error}</p>}
        {!loading && !error && filteredCandidates.length === 0 && <div className="rounded-xl border border-[#26324B] bg-[#0E1525] p-8 text-center text-slate-300">No candidates match those filters.</div>}
        <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
          {visibleCandidates.map((candidate) => {
            const hasEvidence = candidate.promise_counts.total > 0;
            return <article key={candidate.person_id} className={`flex min-h-32 flex-col justify-between rounded-xl border border-[#26324B] p-4 ${hasEvidence ? 'bg-[#141D30]' : 'bg-[#0E1525]'}`}>
              <div className="flex items-start justify-between gap-3"><div className="min-w-0"><h3 className="truncate text-base font-black text-white">{candidate.display_name}</h3><p className="mt-1 text-xs font-semibold text-slate-400">{candidate.state || '-'} / {candidate.chamber} / {partyLabel(candidate.party)}</p></div><span className={`mt-1.5 h-2.5 w-2.5 shrink-0 rounded-full ${partyDot(candidate.party)}`} aria-hidden="true" /></div>
              <div className="mt-4 flex items-center justify-between gap-3 border-t border-[#26324B] pt-3">{hasEvidence ? <span className="rounded-full bg-[#003731] px-2.5 py-1 text-[11px] font-black text-[#B4FFF1]">{candidate.promise_counts.total} sourced {candidate.promise_counts.total === 1 ? 'commitment' : 'commitments'}</span> : <span className="text-xs font-bold text-slate-500">No sourced commitments yet</span>}<Link aria-label={`View promises for ${candidate.display_name}`} to={candidatePath(candidate.person_id)} className={`inline-flex shrink-0 items-center gap-1 text-xs font-black no-underline ${hasEvidence ? 'text-[#F5C438]' : 'text-slate-200'}`}>View promises <ChevronRight className="h-4 w-4" /></Link></div>
            </article>;
          })}
        </div>
        {visibleCount < filteredCandidates.length && <button type="button" onClick={() => setVisibleCount((count) => count + DIRECTORY_PAGE_SIZE)} className="mx-auto mt-6 flex min-h-11 items-center gap-2 rounded-lg border border-[#26324B] bg-[#141D30] px-5 text-sm font-black text-white"><span>Load more candidates</span><ChevronDown className="h-4 w-4" /></button>}
      </section>
    </div>
  </main>;
}

function CommitmentCard({ promise, publicRecord, recordLoading }: { promise: PromiseItem; publicRecord: PromisePublicRecordData | null; recordLoading: boolean }) {
  const meta = STATUS_META[promise.status] || STATUS_META.pending;
  const showProgress = promise.progress > 0 || promise.status !== 'pending' || promise.milestones.length > 0;
  const coverage = getPromiseCoverage(promise.person_id);
  const sourceType = promiseSourceType(promise.person_id);
  const outcomeCriterion = coverage?.criteria[promise.title] || null;
  const evidence = useMemo(
    () => publicRecord ? matchPromiseEvidence(promise, publicRecord.activity, publicRecord.votes) : null,
    [promise, publicRecord],
  );
  return <article className="rounded-2xl border border-white/10 bg-[#0d1420] p-5 sm:p-6">
    <div className="flex flex-wrap items-center gap-2"><span className="rounded-full border border-amber-300/25 bg-amber-300/[.08] px-2.5 py-1 text-[10px] font-black uppercase tracking-[.12em] text-amber-200">{sourceType || (promise.promise_date ? 'Documented promise' : 'Official policy commitment')}</span><span className={`rounded-full border px-2.5 py-1 text-[10px] font-black uppercase tracking-[.1em] ${meta.classes}`}>{meta.label}</span>{promise.category && <span className="text-[10px] font-bold uppercase tracking-[.12em] text-slate-500">{promise.category.replace(/_/g, ' ')}</span>}</div>
    <h3 className="mt-4 text-xl font-black leading-7 text-white">{promise.title}</h3>
    {promise.description && <p className="mt-3 text-sm leading-6 text-slate-300">{promise.description}</p>}
    {outcomeCriterion && <div className="mt-4 rounded-xl border border-blue-400/25 bg-blue-400/[.07] px-3 py-3"><div className="text-[10px] font-black uppercase tracking-[.11em] text-blue-200">How WeThePeople will judge it</div><p className="mb-0 mt-1.5 text-xs leading-5 text-slate-300">{outcomeCriterion}</p></div>}
    {showProgress ? <div className="mt-5"><div className="mb-2 flex justify-between text-xs font-bold text-slate-400"><span>Documented progress</span><span>{promise.progress}%</span></div><div className="h-2 overflow-hidden rounded-full bg-white/[.07]"><div className="h-full rounded-full bg-sky-400" style={{ width: `${Math.max(0, Math.min(100, promise.progress))}%` }} /></div></div> : <p className="mt-4 rounded-xl bg-white/[.04] px-3 py-2 text-xs leading-5 text-slate-400">{evidence && evidence.assessment.status !== 'Not assessed' ? 'Outcome not scored yet. Legislative conduct is assessed below; a kept or broken judgment requires a measurable result.' : 'No legislative action assessed yet. A measurable outcome and sourced evidence are required before this receives a kept or broken judgment.'}</p>}
    <PromisePublicRecord evidence={evidence} loading={recordLoading} compact personName={promise.person_name || promise.person_id} showEmpty={Boolean(coverage)} />
    <div className="mt-5 flex flex-wrap gap-3"><Link to={`/promises/${encodeURIComponent(promise.person_id)}/${promise.id}`} className="inline-flex min-h-10 items-center gap-2 rounded-xl bg-[#0a84ff] px-4 text-sm font-black text-white no-underline">View evidence <ChevronRight className="h-4 w-4" /></Link>{promise.source_url && <a href={promise.source_url} target="_blank" rel="noreferrer" className="inline-flex min-h-10 items-center gap-2 rounded-xl border border-white/10 px-4 text-sm font-bold text-slate-200 no-underline hover:border-white/25">Original source <ExternalLink className="h-4 w-4" /></a>}</div>
  </article>;
}

function CandidatePromises({ personId }: { personId: string }) {
  const [candidate, setCandidate] = useState<PromiseCandidate | null>(null);
  const [promises, setPromises] = useState<PromiseItem[]>([]);
  const [publicRecord, setPublicRecord] = useState<PromisePublicRecordData | null>(null);
  const [recordLoading, setRecordLoading] = useState(true);
  const [status, setStatus] = useState('all');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setRecordLoading(true);
    setPublicRecord(null);
    fetchCandidatePromises(personId)
      .then((response) => { if (!cancelled) { setCandidate(response.candidate); setPromises(response.items); } })
      .catch((reason) => { if (!cancelled) setError(reason instanceof Error ? reason.message : 'Candidate promises could not be loaded.'); })
      .finally(() => { if (!cancelled) setLoading(false); });
    fetchPromisePublicRecord(personId)
      .then((response) => { if (!cancelled) setPublicRecord(response); })
      .catch(() => { if (!cancelled) setPublicRecord(null); })
      .finally(() => { if (!cancelled) setRecordLoading(false); });
    return () => { cancelled = true; };
  }, [personId]);

  const visiblePromises = useMemo(() => status === 'all' ? promises : promises.filter((promise) => promise.status === status), [promises, status]);
  const actionAssessments = useMemo(
    () => publicRecord
      ? promises.map((promise) => matchPromiseEvidence(promise, publicRecord.activity, publicRecord.votes).assessment)
      : [],
    [promises, publicRecord],
  );
  const actionAssessed = actionAssessments.filter((assessment) => assessment.status !== 'Not assessed').length;
  const supportiveRecords = actionAssessments.filter((assessment) => assessment.status === 'Supports promise').length;
  const mixedOrContraryRecords = actionAssessments.filter(
    (assessment) => assessment.status === 'Mixed record' || assessment.status === 'Contradicts promise',
  ).length;
  const evidencePipeline = promises.reduce((totals, promise) => ({
    discovered: totals.discovered + (promise.evidence_process?.discovered || 0),
    reviewed: totals.reviewed + (promise.evidence_process?.reviewed || 0),
    approved: totals.approved + (promise.evidence_process?.approved || 0),
    rejected: totals.rejected + (promise.evidence_process?.rejected || 0),
    pending: totals.pending + (promise.evidence_process?.pending || 0),
  }), { discovered: 0, reviewed: 0, approved: 0, rejected: 0, pending: 0 });
  const coverage = getPromiseCoverage(personId);
  if (loading) return <main id="main-content" className="modern-theme-page grid min-h-screen place-items-center bg-[#070b12] text-slate-300"><div role="status" className="flex flex-col items-center gap-3"><span className="h-8 w-8 animate-spin rounded-full border-2 border-[#F5C438]/30 border-t-[#F5C438]" aria-hidden="true" /><span>Loading promises...</span></div></main>;
  if (error || !candidate) return <main id="main-content" className="modern-theme-page grid min-h-screen place-items-center bg-[#070b12] p-6 text-white"><div className="text-center"><p className="text-red-300">{error || 'Candidate not found.'}</p><Link to="/promises" className="mt-4 inline-flex text-sky-300">Back to all candidates</Link></div></main>;

  const counts = candidate.promise_counts;
  return <main id="main-content" className="modern-theme-page min-h-screen bg-[#070b12] px-4 pb-32 pt-7 text-white sm:px-8">
    <div className="mx-auto max-w-5xl">
      <Link to="/promises" className="inline-flex items-center gap-2 text-sm font-bold text-slate-400 no-underline hover:text-white"><ArrowLeft className="h-4 w-4" />All candidates</Link>
      <header className="mt-5 rounded-[1.75rem] border border-white/10 bg-[radial-gradient(circle_at_10%_0%,rgba(42,113,181,.24),transparent_44%),#0d1420] p-6 sm:p-8">
        <div className="flex flex-col gap-5 sm:flex-row sm:items-center"><CandidateAvatar candidate={candidate} large /><div className="min-w-0 flex-1"><p className="text-[10px] font-black uppercase tracking-[.18em] text-amber-300">Promises &amp; commitments</p><h1 className="mt-2 text-3xl font-black tracking-[-.035em] sm:text-5xl">{candidate.display_name}</h1><p className="mt-2 text-sm font-semibold uppercase tracking-[.1em] text-slate-400">{candidate.state || '-'} / {candidate.chamber} / {partyLabel(candidate.party)}</p></div><Link to={`/politics/people/${encodeURIComponent(candidate.person_id)}`} className="inline-flex min-h-11 items-center justify-center rounded-xl border border-white/12 px-4 text-sm font-bold text-slate-100 no-underline">Full public record</Link></div>
        <div className="mt-6 grid grid-cols-2 gap-2 sm:grid-cols-4">
          <div className="rounded-xl bg-white/[.05] p-3"><strong className="block text-2xl">{counts.total}</strong><span className="text-xs text-slate-400">{coverage ? 'Campaign priorities' : 'Documented'}</span></div>
          <div className="rounded-xl bg-blue-400/[.08] p-3"><strong className="block text-2xl text-blue-200">{coverage ? actionAssessed : counts.partially_fulfilled + counts.fulfilled + counts.broken}</strong><span className="text-xs text-slate-400">{coverage ? 'With assessed action' : 'Assessed'}</span></div>
          <div className="rounded-xl bg-emerald-400/[.08] p-3"><strong className="block text-2xl text-emerald-200">{coverage ? supportiveRecords : counts.fulfilled}</strong><span className="text-xs text-slate-400">{coverage ? 'Supportive record' : 'Kept'}</span></div>
          <div className="rounded-xl bg-red-400/[.08] p-3"><strong className="block text-2xl text-red-200">{coverage ? mixedOrContraryRecords : counts.broken}</strong><span className="text-xs text-slate-400">{coverage ? 'Mixed / contrary' : 'Broken'}</span></div>
        </div>
      </header>

      {coverage && <section className="mt-5 rounded-2xl border border-emerald-400/25 bg-emerald-400/[.07] p-5">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div><p className="m-0 text-[10px] font-black uppercase tracking-[.14em] text-emerald-200">Campaign platform coverage</p><h2 className="mt-2 text-xl font-black text-white">{coverage.reviewedSections} of {coverage.totalSections} official priority sections reviewed</h2><p className="mb-0 mt-2 max-w-3xl text-sm leading-6 text-slate-300">{coverage.scope}</p></div>
          <a href={coverage.sourceUrl} target="_blank" rel="noreferrer" className="inline-flex min-h-10 items-center gap-2 rounded-xl border border-emerald-300/25 px-4 text-sm font-black text-emerald-100 no-underline">Campaign source <ExternalLink className="h-4 w-4" /></a>
        </div>
        <div className="mt-4 grid gap-2 border-t border-emerald-300/15 pt-4 text-xs leading-5 text-slate-300 sm:grid-cols-2"><p className="m-0"><strong className="text-white">Source type:</strong> {coverage.sourceType}. Reviewed {coverage.reviewedOn}.</p><p className="m-0"><strong className="text-white">Evidence rule:</strong> {coverage.evidencePolicy}</p></div>
        <p className="mb-0 mt-3 text-xs leading-5 text-slate-400">Action assessment compares reviewed sponsored or cosponsored bills and clear recorded votes with each promise. It measures conduct-not whether the promised result was ultimately achieved.</p>
        {evidencePipeline.discovered > 0 && <div className="mt-4 rounded-xl border border-white/10 bg-black/20 p-4">
          <p className="m-0 text-[10px] font-black uppercase tracking-[.13em] text-amber-300">Complete evidence pipeline</p>
          <div className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-5">
            <div><strong className="block text-xl text-white">{evidencePipeline.discovered}</strong><span className="text-[10px] uppercase text-slate-400">Candidates found</span></div>
            <div><strong className="block text-xl text-sky-200">{evidencePipeline.reviewed}</strong><span className="text-[10px] uppercase text-slate-400">Reviewed</span></div>
            <div><strong className="block text-xl text-emerald-200">{evidencePipeline.approved}</strong><span className="text-[10px] uppercase text-slate-400">Published evidence</span></div>
            <div><strong className="block text-xl text-red-200">{evidencePipeline.rejected}</strong><span className="text-[10px] uppercase text-slate-400">Excluded</span></div>
            <div><strong className="block text-xl text-amber-200">{evidencePipeline.pending}</strong><span className="text-[10px] uppercase text-slate-400">Awaiting review</span></div>
          </div>
          <p className="mb-0 mt-3 text-xs leading-5 text-slate-400">1. Scan every bill and vote. 2. Review whether it supports, contradicts, or is merely related. 3. Publish approved evidence. 4. Calculate action alignment. Pending and excluded matches never affect the score.</p>
        </div>}
      </section>}

      <div className="mt-6 flex gap-2 overflow-x-auto pb-2">{[['all', 'All'], ['pending', 'Documented'], ['in_progress', 'In progress'], ['partially_fulfilled', 'Partially kept'], ['fulfilled', 'Kept'], ['broken', 'Broken']].map(([value, label]) => <button key={value} onClick={() => setStatus(value)} className={`min-h-10 shrink-0 rounded-full px-4 text-xs font-black ${status === value ? 'bg-white text-slate-950' : 'border border-white/10 bg-white/[.03] text-slate-300'}`}>{label}</button>)}</div>

      {promises.length === 0 ? <section className="mt-5 rounded-2xl border border-white/10 bg-[#0d1420] p-8 text-center"><Target className="mx-auto h-8 w-8 text-slate-500" /><h2 className="mt-4 text-xl font-black">No sourced commitment documented yet</h2><p className="mx-auto mt-2 max-w-xl text-sm leading-6 text-slate-400">This candidate still has a public-record page. A promise appears here only after an official source is attached; WeThePeople will not guess.</p><Link to={`/politics/people/${encodeURIComponent(candidate.person_id)}`} className="mt-5 inline-flex min-h-11 items-center rounded-xl bg-[#0a84ff] px-5 text-sm font-black text-white no-underline">View public record</Link></section> : visiblePromises.length === 0 ? <p className="mt-5 rounded-2xl border border-white/10 bg-[#0d1420] p-6 text-center text-slate-400">No commitments match this status.</p> : <div className="mt-5 space-y-4">{visiblePromises.map((promise) => <CommitmentCard key={promise.id} promise={promise} publicRecord={publicRecord} recordLoading={recordLoading} />)}</div>}
    </div>
  </main>;
}

export default function PromisesPage() {
  const { personId } = useParams<{ personId: string }>();
  return (
    <div className="modern-theme-page min-h-screen bg-[#080D1A]">
      <PoliticsSectorHeader />
      {personId ? <CandidatePromisesWorkspace personId={personId} /> : <StitchCandidateDirectory />}
    </div>
  );
}



