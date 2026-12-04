import { useEffect, useMemo, useState } from 'react';
import { ArrowLeft, ChevronRight, ExternalLink, Search, ShieldCheck, Target, UserRound } from 'lucide-react';
import { Link, useParams } from 'react-router-dom';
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

function CandidateDirectory() {
  const [draftSearch, setDraftSearch] = useState('');
  const [search, setSearch] = useState('');
  const [state, setState] = useState('');
  const [party, setParty] = useState('');
  const [chamber, setChamber] = useState('');
  const [candidates, setCandidates] = useState<PromiseCandidate[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError('');
    fetchPromiseCandidates({ search, state, party, chamber, limit: 600 })
      .then((response) => {
        if (cancelled) return;
        setCandidates(response.items);
        setTotal(response.total);
      })
      .catch((reason) => { if (!cancelled) setError(reason instanceof Error ? reason.message : 'Promises could not be loaded.'); })
      .finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
  }, [search, state, party, chamber]);

  return <main id="main-content" className="min-h-screen bg-[#070b12] px-4 pb-32 pt-8 text-white sm:px-8">
    <div className="mx-auto max-w-6xl">
      <header className="rounded-[1.75rem] border border-white/10 bg-[radial-gradient(circle_at_15%_0%,rgba(42,113,181,.22),transparent_42%),#0d1420] p-6 shadow-2xl shadow-black/20 sm:p-10">
        <div className="flex items-center gap-2 text-[11px] font-black uppercase tracking-[.2em] text-amber-300"><Target className="h-4 w-4" />Public accountability</div>
        <h1 className="mt-4 text-4xl font-black tracking-[-.04em] sm:text-6xl">Promises &amp; commitments</h1>
        <p className="mt-4 max-w-3xl text-base leading-7 text-slate-300 sm:text-lg">Choose a candidate to see what they publicly committed to, the original source, and what the public record shows happened next.</p>
        <div className="mt-5 flex items-start gap-2 rounded-xl border border-emerald-400/20 bg-emerald-400/[.07] p-3 text-sm leading-6 text-emerald-100"><ShieldCheck className="mt-0.5 h-4 w-4 shrink-0" /><span>Official Issues pages are recorded as policy commitments. Only specific, measurable statements are scored as kept or broken.</span></div>
      </header>

      <form onSubmit={(event) => { event.preventDefault(); setSearch(draftSearch.trim()); }} className="mt-6 grid gap-3 rounded-2xl border border-white/10 bg-[#0d1420] p-4 sm:grid-cols-[minmax(220px,1fr)_110px_150px_150px_auto]">
        <label className="relative"><span className="sr-only">Search candidates</span><Search className="pointer-events-none absolute left-3 top-3.5 h-4 w-4 text-slate-500" /><input value={draftSearch} onChange={(event) => setDraftSearch(event.target.value)} className="min-h-11 w-full rounded-xl border border-white/10 bg-[#080d15] pl-10 pr-3 text-sm outline-none focus:border-sky-400" placeholder="Search candidate" /></label>
        <label><span className="sr-only">State</span><input value={state} onChange={(event) => setState(event.target.value.replace(/[^a-z]/gi, '').slice(0, 2).toUpperCase())} className="min-h-11 w-full rounded-xl border border-white/10 bg-[#080d15] px-3 text-sm uppercase outline-none focus:border-sky-400" placeholder="State" /></label>
        <label><span className="sr-only">Party</span><select value={party} onChange={(event) => setParty(event.target.value)} className="min-h-11 w-full rounded-xl border border-white/10 bg-[#080d15] px-3 text-sm outline-none focus:border-sky-400"><option value="">All parties</option><option value="D">Democrat</option><option value="R">Republican</option><option value="I">Independent</option></select></label>
        <label><span className="sr-only">Office</span><select value={chamber} onChange={(event) => setChamber(event.target.value)} className="min-h-11 w-full rounded-xl border border-white/10 bg-[#080d15] px-3 text-sm outline-none focus:border-sky-400"><option value="">All offices</option><option value="house">House</option><option value="senate">Senate</option></select></label>
        <button className="min-h-11 rounded-xl bg-[#0a84ff] px-5 text-sm font-black text-white hover:bg-[#2693ff]">Search</button>
      </form>

      <div className="mb-3 mt-7 flex items-end justify-between gap-3"><div><h2 className="text-2xl font-black">Candidates</h2><p className="mt-1 text-sm text-slate-400">{loading ? 'Loading public records.' : `${total.toLocaleString()} candidates`}</p></div></div>
      {error && <p role="alert" className="rounded-xl border border-red-400/25 bg-red-400/10 p-4 text-sm text-red-200">{error}</p>}
      {!loading && !error && candidates.length === 0 && <div className="rounded-2xl border border-white/10 bg-[#0d1420] p-8 text-center text-slate-300">No candidates match those filters.</div>}
      <div className="grid gap-3 lg:grid-cols-2">
        {candidates.map((candidate) => <Link key={candidate.person_id} to={candidatePath(candidate.person_id)} className="group flex items-center gap-4 rounded-2xl border border-white/10 bg-[#0d1420] p-4 no-underline transition hover:-translate-y-0.5 hover:border-sky-400/45 hover:bg-[#111b2b]">
          <CandidateAvatar candidate={candidate} />
          <div className="min-w-0 flex-1"><h3 className="truncate text-lg font-black text-white">{candidate.display_name}</h3><p className="mt-1 text-xs font-semibold uppercase tracking-[.1em] text-slate-400">{candidate.state || '-'} / {candidate.chamber} / {partyLabel(candidate.party)}</p><p className="mt-2 text-sm text-slate-300">{candidate.promise_counts.total ? `${candidate.promise_counts.total} sourced ${candidate.promise_counts.total === 1 ? 'commitment' : 'commitments'}` : 'No sourced commitments yet'}</p></div>
          <ChevronRight className="h-5 w-5 shrink-0 text-slate-600 transition group-hover:translate-x-0.5 group-hover:text-sky-300" />
        </Link>)}
      </div>
    </div>
  </main>;
}

function CommitmentCard({ promise, publicRecord, recordLoading }: { promise: PromiseItem; publicRecord: PromisePublicRecordData | null; recordLoading: boolean }) {
  const meta = STATUS_META[promise.status] || STATUS_META.pending;
  const showProgress = promise.progress > 0 || promise.status !== 'pending' || promise.milestones.length > 0;
  const evidence = useMemo(
    () => publicRecord ? matchPromiseEvidence(promise, publicRecord.activity, publicRecord.votes) : null,
    [promise, publicRecord],
  );
  return <article className="rounded-2xl border border-white/10 bg-[#0d1420] p-5 sm:p-6">
    <div className="flex flex-wrap items-center gap-2"><span className="rounded-full border border-amber-300/25 bg-amber-300/[.08] px-2.5 py-1 text-[10px] font-black uppercase tracking-[.12em] text-amber-200">{promise.promise_date ? 'Documented promise' : 'Official policy commitment'}</span><span className={`rounded-full border px-2.5 py-1 text-[10px] font-black uppercase tracking-[.1em] ${meta.classes}`}>{meta.label}</span>{promise.category && <span className="text-[10px] font-bold uppercase tracking-[.12em] text-slate-500">{promise.category.replace(/_/g, ' ')}</span>}</div>
    <h3 className="mt-4 text-xl font-black leading-7 text-white">{promise.title}</h3>
    {promise.description && <p className="mt-3 text-sm leading-6 text-slate-300">{promise.description}</p>}
    {showProgress ? <div className="mt-5"><div className="mb-2 flex justify-between text-xs font-bold text-slate-400"><span>Documented progress</span><span>{promise.progress}%</span></div><div className="h-2 overflow-hidden rounded-full bg-white/[.07]"><div className="h-full rounded-full bg-sky-400" style={{ width: `${Math.max(0, Math.min(100, promise.progress))}%` }} /></div></div> : <p className="mt-4 rounded-xl bg-white/[.04] px-3 py-2 text-xs leading-5 text-slate-400">Not scored yet. A measurable outcome and sourced evidence are required before this receives a kept or broken judgment.</p>}
    <PromisePublicRecord evidence={evidence} loading={recordLoading} compact />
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
  if (loading) return <main id="main-content" className="grid min-h-screen place-items-center bg-[#070b12] text-slate-300">Loading promises.</main>;
  if (error || !candidate) return <main id="main-content" className="grid min-h-screen place-items-center bg-[#070b12] p-6 text-white"><div className="text-center"><p className="text-red-300">{error || 'Candidate not found.'}</p><Link to="/promises" className="mt-4 inline-flex text-sky-300">Back to all candidates</Link></div></main>;

  const counts = candidate.promise_counts;
  return <main id="main-content" className="min-h-screen bg-[#070b12] px-4 pb-32 pt-7 text-white sm:px-8">
    <div className="mx-auto max-w-5xl">
      <Link to="/promises" className="inline-flex items-center gap-2 text-sm font-bold text-slate-400 no-underline hover:text-white"><ArrowLeft className="h-4 w-4" />All candidates</Link>
      <header className="mt-5 rounded-[1.75rem] border border-white/10 bg-[radial-gradient(circle_at_10%_0%,rgba(42,113,181,.24),transparent_44%),#0d1420] p-6 sm:p-8">
        <div className="flex flex-col gap-5 sm:flex-row sm:items-center"><CandidateAvatar candidate={candidate} large /><div className="min-w-0 flex-1"><p className="text-[10px] font-black uppercase tracking-[.18em] text-amber-300">Promises &amp; commitments</p><h1 className="mt-2 text-3xl font-black tracking-[-.035em] sm:text-5xl">{candidate.display_name}</h1><p className="mt-2 text-sm font-semibold uppercase tracking-[.1em] text-slate-400">{candidate.state || '-'} / {candidate.chamber} / {partyLabel(candidate.party)}</p></div><Link to={`/politics/people/${encodeURIComponent(candidate.person_id)}`} className="inline-flex min-h-11 items-center justify-center rounded-xl border border-white/12 px-4 text-sm font-bold text-slate-100 no-underline">Full public record</Link></div>
        <div className="mt-6 grid grid-cols-2 gap-2 sm:grid-cols-4"><div className="rounded-xl bg-white/[.05] p-3"><strong className="block text-2xl">{counts.total}</strong><span className="text-xs text-slate-400">Documented</span></div><div className="rounded-xl bg-blue-400/[.08] p-3"><strong className="block text-2xl text-blue-200">{counts.in_progress + counts.partially_fulfilled}</strong><span className="text-xs text-slate-400">In progress</span></div><div className="rounded-xl bg-emerald-400/[.08] p-3"><strong className="block text-2xl text-emerald-200">{counts.fulfilled}</strong><span className="text-xs text-slate-400">Kept</span></div><div className="rounded-xl bg-red-400/[.08] p-3"><strong className="block text-2xl text-red-200">{counts.broken}</strong><span className="text-xs text-slate-400">Broken</span></div></div>
      </header>

      <div className="mt-6 flex gap-2 overflow-x-auto pb-2">{[['all', 'All'], ['pending', 'Documented'], ['in_progress', 'In progress'], ['partially_fulfilled', 'Partially kept'], ['fulfilled', 'Kept'], ['broken', 'Broken']].map(([value, label]) => <button key={value} onClick={() => setStatus(value)} className={`min-h-10 shrink-0 rounded-full px-4 text-xs font-black ${status === value ? 'bg-white text-slate-950' : 'border border-white/10 bg-white/[.03] text-slate-300'}`}>{label}</button>)}</div>

      {promises.length === 0 ? <section className="mt-5 rounded-2xl border border-white/10 bg-[#0d1420] p-8 text-center"><Target className="mx-auto h-8 w-8 text-slate-500" /><h2 className="mt-4 text-xl font-black">No sourced commitment documented yet</h2><p className="mx-auto mt-2 max-w-xl text-sm leading-6 text-slate-400">This candidate still has a public-record page. A promise appears here only after an official source is attached; WeThePeople will not guess.</p><Link to={`/politics/people/${encodeURIComponent(candidate.person_id)}`} className="mt-5 inline-flex min-h-11 items-center rounded-xl bg-[#0a84ff] px-5 text-sm font-black text-white no-underline">View public record</Link></section> : visiblePromises.length === 0 ? <p className="mt-5 rounded-2xl border border-white/10 bg-[#0d1420] p-6 text-center text-slate-400">No commitments match this status.</p> : <div className="mt-5 space-y-4">{visiblePromises.map((promise) => <CommitmentCard key={promise.id} promise={promise} publicRecord={publicRecord} recordLoading={recordLoading} />)}</div>}
    </div>
  </main>;
}

export default function PromisesPage() {
  const { personId } = useParams<{ personId: string }>();
  return (
    <div className="min-h-screen bg-[#070b12]">
      <PoliticsSectorHeader />
      {personId ? <CandidatePromises personId={personId} /> : <CandidateDirectory />}
    </div>
  );
}

