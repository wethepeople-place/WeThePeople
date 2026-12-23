import { useEffect, useLayoutEffect, useMemo, useRef, useState, type MouseEvent } from 'react';
import {
  ArrowLeft,
  Bell,
  Check,
  ChevronDown,
  ChevronRight,
  Clock3,
  ExternalLink,
  FileText,
  LoaderCircle,
  Search,
  ShieldCheck,
  Target,
  UserRound,
  Vote,
  X,
} from 'lucide-react';
import { Link } from 'react-router-dom';
import {
  fetchCandidatePromises,
  fetchPromisePublicRecord,
  type PromiseCandidate,
  type PromiseItem,
  type PromisePublicRecordData,
} from '../api/civic';
import FollowButton from '../components/FollowButton';
import CommunityPromiseReview from '../components/CommunityPromiseReview';
import {
  matchPromiseEvidence,
  type PromiseEvidenceMatch,
} from '../lib/promiseEvidence';
import { getPromiseCoverage, promiseSourceType } from '../lib/promiseCoverage';

type PromiseWithEvidence = {
  promise: PromiseItem;
  evidence: PromiseEvidenceMatch | null;
};

type ActionFilter = 'all' | 'supportive' | 'mixed' | 'not-assessed';

function actionVerdict(item: PromiseWithEvidence): 'kept' | 'broken' | 'mixed' | 'pending' {
  if (item.promise.action_verdict?.verdict) return item.promise.action_verdict.verdict;
  const assessment = item.evidence?.assessment;
  if (!assessment || assessment.status === 'Not assessed') return 'pending';
  if (assessment.supporting_actions > 0 && assessment.contradicting_actions > 0) return 'mixed';
  if (assessment.supporting_actions > 0) return 'kept';
  if (assessment.contradicting_actions > 0) return 'broken';
  return 'pending';
}

const ACTION_VERDICT_META = {
  kept: { label: 'Kept by actions', color: 'text-emerald-200', border: 'border-emerald-400/40 bg-emerald-400/10' },
  broken: { label: 'Broken by actions', color: 'text-red-200', border: 'border-red-400/40 bg-red-400/10' },
  mixed: { label: 'Mixed record', color: 'text-amber-200', border: 'border-amber-400/40 bg-amber-400/10' },
  pending: { label: 'Pending', color: 'text-slate-200', border: 'border-slate-500/40 bg-slate-500/10' },
};

function partyLabel(party: string | null) {
  if (party === 'D') return 'Democrat';
  if (party === 'R') return 'Republican';
  if (party === 'I') return 'Independent';
  return party || 'Party unavailable';
}

function CandidateAvatar({ candidate }: { candidate: PromiseCandidate }) {
  if (candidate.photo_url) {
    return <img src={candidate.photo_url} alt="" className="h-16 w-16 shrink-0 rounded-2xl object-cover ring-1 ring-white/15 sm:h-20 sm:w-20" />;
  }
  return <span className="grid h-16 w-16 shrink-0 place-items-center rounded-2xl bg-white/[.06] text-slate-400 ring-1 ring-white/10 sm:h-20 sm:w-20"><UserRound className="h-8 w-8" /></span>;
}

function ScoreCard({ value, label, detail, tone, icon }: { value: number; label: string; detail: string; tone: string; icon: React.ReactNode }) {
  return <div className="rounded-xl border border-[#27334A] bg-[#111A2A] p-3 sm:p-4">
    <div className="flex items-start justify-between gap-2"><strong className={`text-2xl font-black tabular-nums sm:text-3xl ${tone}`}>{value}</strong><span className={tone}>{icon}</span></div>
    <span className="mt-2 block text-sm font-black text-white">{label}</span>
    <span className="mt-1 block text-[11px] leading-4 text-slate-400">{detail}</span>
  </div>;
}

function ActionBadge({ evidence }: { evidence: PromiseEvidenceMatch | null }) {
  const status = evidence?.assessment.status || 'Not assessed';
  const style = status === 'Supports promise'
    ? 'border-emerald-400/35 bg-emerald-400/10 text-emerald-200'
    : status === 'Contradicts promise'
      ? 'border-red-400/35 bg-red-400/10 text-red-200'
      : status === 'Mixed record'
        ? 'border-amber-400/35 bg-amber-400/10 text-amber-200'
        : 'border-slate-500/35 bg-slate-500/10 text-slate-300';
  return <span className={`inline-flex rounded-full border px-2.5 py-1 text-[10px] font-black uppercase tracking-[.08em] ${style}`}>{status}</span>;
}

function EvidenceRow({ entry, kind }: { entry: PromiseEvidenceMatch['bills'][number] | PromiseEvidenceMatch['votes'][number]; kind: 'bill' | 'vote' }) {
  const supports = entry.evidence_disposition === 'Supports';
  const contradicts = entry.evidence_disposition === 'Contradicts';
  const destination = kind === 'bill' ? `/politics/bill/${encodeURIComponent(String(entry.bill_id || ''))}` : `/politics/vote/${'vote_id' in entry ? entry.vote_id : ''}`;
  const title = kind === 'bill' && 'title' in entry ? entry.title : ('question' in entry ? entry.question : 'Recorded action');
  const subline = kind === 'bill' && 'role' in entry
    ? `${entry.role === 'sponsor' || entry.role === 'sponsored' ? 'Sponsored' : 'Cosponsored'} legislation`
    : `Voted ${'position' in entry ? entry.position : ''}`;
  return <article className="rounded-xl border border-[#27334A] bg-[#0A1220] p-3">
    <div className="flex flex-wrap items-center gap-2">
      <span className="inline-flex items-center gap-1 text-[10px] font-black uppercase tracking-[.1em] text-slate-400">{kind === 'bill' ? <FileText className="h-3.5 w-3.5" /> : <Vote className="h-3.5 w-3.5" />}{subline}</span>
      <span className={`rounded-full px-2 py-0.5 text-[10px] font-black ${supports ? 'bg-emerald-400/10 text-emerald-200' : contradicts ? 'bg-red-400/10 text-red-200' : 'bg-slate-400/10 text-slate-300'}`}>{entry.evidence_disposition}</span>
    </div>
    <Link to={destination} className="mt-2 block text-sm font-black leading-5 text-white no-underline hover:text-[#F5C438]">{title}</Link>
    <p className="mb-0 mt-1.5 text-xs leading-5 text-slate-400">{entry.evidence_reason}</p>
  </article>;
}

function PromiseDetail({ item, coverage, recordLoading }: { item: PromiseWithEvidence; coverage: ReturnType<typeof getPromiseCoverage>; recordLoading: boolean }) {
  const { promise, evidence } = item;
  const meta = ACTION_VERDICT_META[actionVerdict(item)];
  const criterion = coverage?.criteria[promise.title] || null;
  const assessment = evidence?.assessment;
  const evidenceCount = (evidence?.bills.length || 0) + (evidence?.votes.length || 0);
  const sourceType = promiseSourceType(promise.person_id) || (promise.promise_date ? 'Documented campaign promise' : 'Official policy commitment');
  return <article className="overflow-hidden rounded-2xl border border-[#27334A] bg-[#111A2A]">
    <div className="border-b border-[#27334A] p-4 sm:p-6">
      <div className="flex flex-wrap items-center gap-2">
        <span className="rounded-full border border-[#F5C438]/35 bg-[#F5C438]/10 px-2.5 py-1 text-[10px] font-black uppercase tracking-[.1em] text-[#FFDF94]">{sourceType}</span>
        <span className={`rounded-full border px-2.5 py-1 text-[10px] font-black uppercase tracking-[.1em] ${meta.border} ${meta.color}`}>{meta.label}</span>
        {promise.category && <span className="text-[10px] font-black uppercase tracking-[.12em] text-slate-500">{promise.category.replace(/_/g, ' ')}</span>}
      </div>
      <h2 className="mt-4 text-2xl font-black leading-tight tracking-[-.025em] text-white sm:text-3xl">{promise.title}</h2>
      {promise.description && <p className="mt-3 text-sm leading-6 text-slate-300 sm:text-base">{promise.description}</p>}
      <div className="mt-5 flex flex-col gap-3 border-t border-[#27334A] pt-4 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <p className="m-0 text-xs font-black text-white">Follow this promise</p>
          <p className="mb-0 mt-1 text-[11px] leading-4 text-slate-400">Get updates when reviewed evidence or the outcome changes.</p>
        </div>
        <FollowButton entityType="promise" entityId={String(promise.id)} entityName={promise.title} sector={promise.category} />
      </div>
      {promise.source_url && <a href={promise.source_url} target="_blank" rel="noreferrer" className="mt-4 inline-flex items-center gap-2 text-xs font-black text-[#F5C438] no-underline">Read original campaign source <ExternalLink className="h-3.5 w-3.5" /></a>}
    </div>

    <div className="space-y-5 p-4 sm:p-6">
      <section aria-labelledby={`promise-${promise.id}-meaning`}>
        <div className="flex items-center gap-2 text-xs font-black uppercase tracking-[.12em] text-[#F5C438]"><span className="grid h-6 w-6 place-items-center rounded-full bg-[#F5C438] text-[#070B12]">1</span>The promise</div>
        <h3 id={`promise-${promise.id}-meaning`} className="mt-3 text-base font-black text-white">What would count as kept?</h3>
        <p className="mb-0 mt-2 rounded-xl border border-blue-400/20 bg-blue-400/[.06] p-3 text-sm leading-6 text-slate-300">{criterion || 'A kept or broken result requires a measurable outcome supported by published source evidence. Legislative activity alone does not decide the outcome.'}</p>
      </section>

      <section className="border-t border-[#27334A] pt-5" aria-labelledby={`promise-${promise.id}-actions`}>
        <div className="flex flex-wrap items-center justify-between gap-2"><div className="flex items-center gap-2 text-xs font-black uppercase tracking-[.12em] text-[#4D8EFF]"><span className="grid h-6 w-6 place-items-center rounded-full bg-[#4D8EFF] text-white">2</span>Legislative actions</div><ActionBadge evidence={evidence} /></div>
        <h3 id={`promise-${promise.id}-actions`} className="mt-3 text-base font-black text-white">How sponsored bills and votes line up</h3>
        {recordLoading ? <p className="mt-3 text-sm text-slate-400">Checking the public record.</p> : <>
          <p className="mt-2 text-sm leading-6 text-slate-300">{assessment?.explanation || 'No sponsorship or clear final-passage vote has been reviewed against this promise yet.'}</p>
          {assessment?.alignment_percent !== null && assessment?.alignment_percent !== undefined && <div className="mt-3"><div className="flex justify-between text-xs font-bold text-slate-400"><span>Reviewed action alignment</span><span>{assessment.alignment_percent}%</span></div><div className="mt-2 h-2 overflow-hidden rounded-full bg-red-400/20"><div className="h-full rounded-full bg-emerald-400" style={{ width: `${assessment.alignment_percent}%` }} /></div></div>}
          <div className="mt-3 grid grid-cols-3 gap-2 text-center"><div className="rounded-lg bg-emerald-400/[.07] p-2"><strong className="block text-lg text-emerald-200">{assessment?.supporting_actions || 0}</strong><span className="text-[10px] text-slate-400">Supports</span></div><div className="rounded-lg bg-red-400/[.07] p-2"><strong className="block text-lg text-red-200">{assessment?.contradicting_actions || 0}</strong><span className="text-[10px] text-slate-400">Contradicts</span></div><div className="rounded-lg bg-white/[.04] p-2"><strong className="block text-lg text-slate-200">{assessment?.related_actions || 0}</strong><span className="text-[10px] text-slate-400">Related</span></div></div>
        </>}
      </section>

      <section className="border-t border-[#27334A] pt-5" aria-labelledby={`promise-${promise.id}-evidence`}>
        <div className="flex items-center gap-2 text-xs font-black uppercase tracking-[.12em] text-[#25BFAD]"><span className="grid h-6 w-6 place-items-center rounded-full bg-[#25BFAD] text-[#052420]">3</span>Evidence</div>
        <h3 id={`promise-${promise.id}-evidence`} className="mt-3 text-base font-black text-white">Reviewed bills and recorded votes</h3>
        {recordLoading ? <p className="mt-3 text-sm text-slate-400">Loading reviewed evidence.</p> : evidenceCount === 0 ? <p className="mt-3 rounded-xl border border-dashed border-[#3A465C] p-4 text-sm leading-6 text-slate-400">No action has passed editorial review for this promise yet. It remains pending-not kept or broken.</p> : <div className="mt-3 space-y-2">{evidence?.bills.map((bill) => <EvidenceRow key={`bill-${bill.bill_id}`} entry={bill} kind="bill" />)}{evidence?.votes.map((vote) => <EvidenceRow key={`vote-${vote.vote_id}`} entry={vote} kind="vote" />)}</div>}
        <div className="mt-4 flex flex-wrap gap-3"><Link to={`/promises/${encodeURIComponent(promise.person_id)}/${promise.id}`} className="inline-flex min-h-10 items-center gap-2 rounded-lg bg-[#F5C438] px-4 text-xs font-black text-[#070B12] no-underline">View full evidence <ChevronRight className="h-4 w-4" /></Link>{promise.evidence_process && <details className="group w-full rounded-xl border border-[#27334A] bg-[#0A1220] p-3"><summary className="cursor-pointer text-xs font-black text-slate-200">How this evidence was reviewed</summary><p className="mb-0 mt-2 text-xs leading-5 text-slate-400">{promise.evidence_process.rule} {promise.evidence_process.approved} approved, {promise.evidence_process.rejected} excluded, and {promise.evidence_process.pending} awaiting review.</p></details>}</div>
      </section>
    </div>
  </article>;
}

function PromiseIndexButton({ item, selected, onClick, number }: { item: PromiseWithEvidence; selected: boolean; onClick: (event: MouseEvent<HTMLButtonElement>) => void; number: number }) {
  const meta = ACTION_VERDICT_META[actionVerdict(item)];
  return <button type="button" onClick={onClick} aria-expanded={selected} className={`w-full scroll-mt-28 rounded-xl border p-3 text-left transition ${selected ? 'border-[#F5C438] bg-[#1B2230]' : 'border-[#27334A] bg-[#111A2A] hover:border-[#43516A]'}`}>
    <div className="flex items-start gap-3"><span className={`mt-0.5 grid h-7 w-7 shrink-0 place-items-center rounded-full text-xs font-black ${selected ? 'bg-[#F5C438] text-[#070B12]' : 'bg-[#202B3E] text-slate-300'}`}>{number}</span><span className="min-w-0 flex-1"><span className="block text-sm font-black leading-5 text-white">{item.promise.title}</span><span className="mt-2 flex flex-wrap items-center gap-2"><span className={`text-[10px] font-black uppercase ${meta.color}`}>{meta.label}</span><ActionBadge evidence={item.evidence} /></span></span><ChevronDown className={`mt-1 h-4 w-4 shrink-0 text-slate-400 transition ${selected ? 'rotate-180' : ''}`} /></div>
  </button>;
}

export default function CandidatePromisesWorkspace({ personId }: { personId: string }) {
  const [candidate, setCandidate] = useState<PromiseCandidate | null>(null);
  const [promises, setPromises] = useState<PromiseItem[]>([]);
  const [publicRecord, setPublicRecord] = useState<PromisePublicRecordData | null>(null);
  const [loading, setLoading] = useState(true);
  const [recordLoading, setRecordLoading] = useState(true);
  const [error, setError] = useState('');
  const [query, setQuery] = useState('');
  const [topic, setTopic] = useState('all');
  const [actionFilter, setActionFilter] = useState<ActionFilter>('all');
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [methodOpen, setMethodOpen] = useState(false);
  const [desktop, setDesktop] = useState(() => typeof window === 'undefined' || !window.matchMedia || window.matchMedia('(min-width: 1024px)').matches);
  const detailRef = useRef<HTMLDivElement>(null);
  const openingPromiseRef = useRef<HTMLButtonElement | null>(null);

  useEffect(() => {
    if (!window.matchMedia) return;
    const media = window.matchMedia('(min-width: 1024px)');
    const update = () => setDesktop(media.matches);
    update();
    media.addEventListener('change', update);
    return () => media.removeEventListener('change', update);
  }, []);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setRecordLoading(true);
    setError('');
    setCandidate(null);
    setPromises([]);
    setPublicRecord(null);

    fetchCandidatePromises(personId)
      .then((result) => {
        if (cancelled) return;
        setCandidate(result.candidate);
        setPromises(result.items);
        setSelectedId(result.items[0]?.id || null);
      })
      .catch((reason) => {
        if (!cancelled) {
          setError(reason instanceof Error ? reason.message : 'Candidate promises could not be loaded.');
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    fetchPromisePublicRecord(personId)
      .then((record) => {
        if (!cancelled) setPublicRecord(record);
      })
      .catch(() => {
        // Promise cards remain usable while the slower public-record
        // assessment is unavailable.
      })
      .finally(() => {
        if (!cancelled) setRecordLoading(false);
      });
    return () => { cancelled = true; };
  }, [personId]);

  const items = useMemo<PromiseWithEvidence[]>(() => promises.map((promise) => ({
    promise,
    evidence: publicRecord ? matchPromiseEvidence(promise, publicRecord.activity, publicRecord.votes) : null,
  })), [promises, publicRecord]);
  const topics = useMemo(() => Array.from(new Set(promises.map((promise) => promise.category).filter(Boolean))).sort(), [promises]);
  const visibleItems = useMemo(() => items.filter((item) => {
    const text = `${item.promise.title} ${item.promise.description}`.toLowerCase();
    if (query && !text.includes(query.toLowerCase())) return false;
    if (topic !== 'all' && item.promise.category !== topic) return false;
    const status = item.evidence?.assessment.status || 'Not assessed';
    if (actionFilter === 'supportive' && status !== 'Supports promise') return false;
    if (actionFilter === 'mixed' && status !== 'Mixed record' && status !== 'Contradicts promise') return false;
    if (actionFilter === 'not-assessed' && status !== 'Not assessed') return false;
    return true;
  }), [actionFilter, items, query, topic]);

  useEffect(() => {
    if (desktop && visibleItems.length && !visibleItems.some((item) => item.promise.id === selectedId)) {
      setSelectedId(visibleItems[0].promise.id);
    }
  }, [desktop, selectedId, visibleItems]);

  useLayoutEffect(() => {
    openingPromiseRef.current?.scrollIntoView({ block: 'start', behavior: 'instant' });
    openingPromiseRef.current = null;
  }, [selectedId]);

  const selected = visibleItems.find((item) => item.promise.id === selectedId) || visibleItems[0] || null;
  const selectDesktopPromise = (promiseId: number) => {
    if (promiseId === selectedId) return;
    setSelectedId(promiseId);
    detailRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  };
  const coverage = getPromiseCoverage(personId);
  const counts = candidate?.promise_counts;
  const derivedActionCounts = items.reduce((total, item) => {
    total[actionVerdict(item)] += 1;
    return total;
  }, { kept: 0, broken: 0, mixed: 0, pending: 0 });
  const actionCounts = candidate?.action_counts || { total: items.length, ...derivedActionCounts };
  const assessed = items.filter((item) => item.evidence?.assessment.status !== 'Not assessed').length;
  const supportive = items.filter((item) => item.evidence?.assessment.status === 'Supports promise').length;
  const mixed = items.filter((item) => ['Mixed record', 'Contradicts promise'].includes(item.evidence?.assessment.status || '')).length;
  const pipeline = promises.reduce((total, promise) => ({
    discovered: total.discovered + (promise.evidence_process?.discovered || 0),
    reviewed: total.reviewed + (promise.evidence_process?.reviewed || 0),
    approved: total.approved + (promise.evidence_process?.approved || 0),
    rejected: total.rejected + (promise.evidence_process?.rejected || 0),
    pending: total.pending + (promise.evidence_process?.pending || 0),
  }), { discovered: 0, reviewed: 0, approved: 0, rejected: 0, pending: 0 });

  if (loading) return <main id="main-content" className="modern-theme-page grid min-h-screen place-items-center bg-[#080D1A] text-slate-300"><div role="status" className="flex flex-col items-center gap-3"><LoaderCircle className="h-8 w-8 animate-spin text-[#F5C438]" aria-hidden="true" /><span>Loading promises...</span></div></main>;
  if (error || !candidate || !counts) return <main id="main-content" className="modern-theme-page grid min-h-screen place-items-center bg-[#080D1A] p-6 text-white"><div className="text-center"><p className="text-red-300">{error || 'Candidate not found.'}</p><Link to="/promises" className="mt-4 inline-flex text-[#F5C438]">Back to all candidates</Link></div></main>;

  return <main id="main-content" className="modern-theme-page min-h-screen bg-[#080D1A] pb-32 text-slate-100">
    <section className="border-b border-[#27334A] bg-[#0E1525]">
      <div className="mx-auto max-w-7xl px-4 py-6 sm:px-6 sm:py-8">
        <Link to="/promises" className="inline-flex items-center gap-2 text-xs font-black text-slate-400 no-underline hover:text-white"><ArrowLeft className="h-4 w-4" />All candidates</Link>
        <div className="mt-5 flex flex-col gap-5 md:flex-row md:items-center">
          <CandidateAvatar candidate={candidate} />
          <div className="min-w-0 flex-1"><p className="m-0 text-[10px] font-black uppercase tracking-[.18em] text-[#F5C438]">Campaign promise tracker</p><h1 className="mt-2 text-3xl font-black tracking-[-.04em] text-white sm:text-5xl">{candidate.display_name}</h1><p className="mt-2 text-xs font-bold uppercase tracking-[.1em] text-slate-400">{candidate.state || '-'} / {candidate.chamber} / {partyLabel(candidate.party)}</p></div>
          <Link to={`/politics/people/${encodeURIComponent(candidate.person_id)}`} className="inline-flex min-h-11 items-center justify-center rounded-lg border border-[#3A465C] px-4 text-sm font-black text-white no-underline">Full public record</Link>
        </div>

        <div className="mt-6 grid grid-cols-2 gap-2 lg:grid-cols-4 lg:gap-3">
          <ScoreCard value={counts.total} label="Promises made" detail="Sourced campaign promises" tone="text-white" icon={<Target className="h-5 w-5" />} />
          <ScoreCard value={actionCounts.kept} label="Kept" detail="Reviewed actions align" tone="text-emerald-300" icon={<Check className="h-5 w-5" />} />
          <ScoreCard value={actionCounts.broken} label="Broken" detail="Reviewed actions contradict" tone="text-red-300" icon={<X className="h-5 w-5" />} />
          <ScoreCard value={actionCounts.mixed + actionCounts.pending} label="Mixed / pending" detail={`${actionCounts.mixed} mixed, ${actionCounts.pending} pending`} tone="text-amber-200" icon={<Clock3 className="h-5 w-5" />} />
        </div>

        <section className="mt-4 rounded-xl border border-[#27334A] bg-[#111A2A] p-4" aria-labelledby="action-summary-heading">
          <div className="flex flex-wrap items-start justify-between gap-3"><div><p className="m-0 text-[10px] font-black uppercase tracking-[.14em] text-[#4D8EFF]">Automatic authenticity verdict</p><h2 id="action-summary-heading" className="mt-1 text-base font-black text-white">Votes and sponsored bills vs. promises</h2></div><button type="button" onClick={() => setMethodOpen(true)} className="inline-flex min-h-9 items-center gap-2 rounded-lg border border-[#3A465C] px-3 text-xs font-black text-slate-200"><ShieldCheck className="h-4 w-4 text-[#25BFAD]" />How this was assessed</button></div>
          <div className="mt-4 grid grid-cols-3 gap-2"><div><strong className="block text-xl text-white">{assessed}</strong><span className="text-[10px] text-slate-400">Promises assessed</span></div><div><strong className="block text-xl text-emerald-200">{supportive}</strong><span className="text-[10px] text-slate-400">Supportive records</span></div><div><strong className="block text-xl text-amber-200">{mixed}</strong><span className="text-[10px] text-slate-400">Mixed / contrary</span></div></div>
          <p className="mb-0 mt-3 text-xs leading-5 text-slate-400"><strong className="text-white">Kept and Broken measure authenticity:</strong> whether approved votes and bill sponsorship align with the campaign promise. They do not claim that the real-world policy result was achieved.</p>
        </section>
        <CommunityPromiseReview personId={personId} />
      </div>
    </section>

    <div className="mx-auto max-w-7xl px-4 py-6 sm:px-6">
      <section aria-label="Filter promises" className="grid gap-3 rounded-xl border border-[#27334A] bg-[#0E1525] p-3 md:grid-cols-[minmax(0,1fr)_220px_220px]">
        <label className="relative"><span className="sr-only">Search promises</span><Search className="pointer-events-none absolute left-3 top-3.5 h-4 w-4 text-slate-500" /><input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search promises" className="min-h-11 w-full rounded-lg border border-[#27334A] bg-[#080D1A] pl-10 pr-3 text-sm text-white outline-none focus:border-[#F5C438]" /></label>
        <label><span className="sr-only">Filter by topic</span><select value={topic} onChange={(event) => setTopic(event.target.value)} className="min-h-11 w-full rounded-lg border border-[#27334A] bg-[#080D1A] px-3 text-sm text-white"><option value="all">All topics</option>{topics.map((value) => <option key={value} value={value}>{value.replace(/_/g, ' ')}</option>)}</select></label>
        <label><span className="sr-only">Filter by action assessment</span><select value={actionFilter} onChange={(event) => setActionFilter(event.target.value as ActionFilter)} className="min-h-11 w-full rounded-lg border border-[#27334A] bg-[#080D1A] px-3 text-sm text-white"><option value="all">All action records</option><option value="supportive">Supportive</option><option value="mixed">Mixed / contrary</option><option value="not-assessed">Not assessed</option></select></label>
      </section>

      <div className="mt-3 text-xs text-slate-400">Showing {visibleItems.length} of {items.length} promises</div>
      {visibleItems.length === 0 ? <div className="mt-5 rounded-xl border border-[#27334A] bg-[#111A2A] p-8 text-center text-slate-400">No promises match these filters.</div> : desktop ? <div className="mt-5 grid items-start gap-5 lg:grid-cols-[360px_minmax(0,1fr)]"><aside className="sticky top-4 space-y-2" aria-label="Promise index">{visibleItems.map((item, index) => <PromiseIndexButton key={item.promise.id} item={item} number={index + 1} selected={selected?.promise.id === item.promise.id} onClick={() => selectDesktopPromise(item.promise.id)} />)}</aside>{selected && <div ref={detailRef} className="scroll-mt-28"><PromiseDetail item={selected} coverage={coverage} recordLoading={recordLoading} /></div>}</div> : (
        <div className="mt-5 space-y-3">
          {visibleItems.map((item, index) => {
            const promiseId = item.promise.id;
            const expanded = selectedId === promiseId;
            return (
              <div key={promiseId}>
                <PromiseIndexButton
                  item={item}
                  number={index + 1}
                  selected={expanded}
                  onClick={(event) => {
                    openingPromiseRef.current = expanded ? null : event.currentTarget;
                    setSelectedId(expanded ? null : promiseId);
                  }}
                />
                {expanded && <div className="mt-2"><PromiseDetail item={item} coverage={coverage} recordLoading={recordLoading} /></div>}
              </div>
            );
          })}
        </div>
      )}
    </div>

    {methodOpen && <div className="fixed inset-0 z-[90] flex items-end justify-center bg-black/70 p-0 backdrop-blur-sm sm:items-center sm:p-6" role="dialog" aria-modal="true" aria-labelledby="methodology-heading" onMouseDown={(event) => { if (event.target === event.currentTarget) setMethodOpen(false); }}><section className="max-h-[90vh] w-full max-w-2xl overflow-y-auto rounded-t-2xl border border-[#3A465C] bg-[#111A2A] p-5 sm:rounded-2xl sm:p-6"><div className="flex items-start justify-between gap-4"><div><p className="m-0 text-[10px] font-black uppercase tracking-[.14em] text-[#25BFAD]">Transparent methodology</p><h2 id="methodology-heading" className="mt-2 text-2xl font-black text-white">How this was assessed</h2></div><button type="button" aria-label="Close methodology" onClick={() => setMethodOpen(false)} className="grid h-10 w-10 place-items-center rounded-full border border-[#3A465C] text-slate-300"><X className="h-5 w-5" /></button></div><div className="mt-5 space-y-4 text-sm leading-6 text-slate-300"><p><strong className="text-white">Promises made:</strong> sourced statements from the candidate's official campaign platform. {coverage ? `${coverage.reviewedSections} of ${coverage.totalSections} platform sections were reviewed.` : 'Each promise requires an original source.'}</p><p><strong className="text-white">Kept by actions:</strong> approved votes or sponsored bills support the promise and none contradict it.</p><p><strong className="text-white">Broken by actions:</strong> approved legislative evidence contradicts the promise and none supports it. Evidence in both directions produces a Mixed verdict.</p><p><strong className="text-white">Important:</strong> this measures the authenticity of legislative conduct, not whether the promised real-world policy outcome happened.</p>{coverage && <p><strong className="text-white">Evidence rule:</strong> {coverage.evidencePolicy}</p>}<div className="rounded-xl border border-[#27334A] bg-[#080D1A] p-4"><h3 className="m-0 text-sm font-black text-white">Evidence review pipeline</h3><div className="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-5"><div><strong className="block text-xl text-white">{pipeline.discovered}</strong><span className="text-[10px] text-slate-400">Found</span></div><div><strong className="block text-xl text-blue-200">{pipeline.reviewed}</strong><span className="text-[10px] text-slate-400">Reviewed</span></div><div><strong className="block text-xl text-emerald-200">{pipeline.approved}</strong><span className="text-[10px] text-slate-400">Published</span></div><div><strong className="block text-xl text-red-200">{pipeline.rejected}</strong><span className="text-[10px] text-slate-400">Excluded</span></div><div><strong className="block text-xl text-amber-200">{pipeline.pending}</strong><span className="text-[10px] text-slate-400">Pending</span></div></div></div>{coverage && <a href={coverage.sourceUrl} target="_blank" rel="noreferrer" className="inline-flex items-center gap-2 font-black text-[#F5C438] no-underline">Open campaign source <ExternalLink className="h-4 w-4" /></a>}</div></section></div>}
  </main>;
}

