import { FileText, Scale, Vote } from 'lucide-react';
import { Link } from 'react-router-dom';
import { isSponsorRole, type PromiseEvidenceMatch } from '../lib/promiseEvidence';
import { summaryToPoints } from '../utils/summaryPoints';

type Props = {
  evidence: PromiseEvidenceMatch | null;
  loading?: boolean;
  compact?: boolean;
  personName?: string;
  showEmpty?: boolean;
};

function dateLabel(value: string | null) {
  if (!value) return '';
  const date = new Date(`${value.slice(0, 10)}T12:00:00`);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' });
}

function statusLabel(value: string | null) {
  if (!value) return '';
  const normalized = value.replace(/_/g, ' ').trim();
  return normalized.charAt(0).toUpperCase() + normalized.slice(1);
}

function connectionPoint(reason: string) {
  const normalized = reason
    .replace(/^(Sponsored|Cosponsored) legislation addressing\s+/i, '')
    .replace(/^Recorded vote on legislation addressing\s+/i, '')
    .replace(/[.\s]+$/, '');
  return normalized ? `Promise connection: ${normalized}.` : '';
}

function billKeyPoints(bill: PromiseEvidenceMatch['bills'][number], compact: boolean) {
  const points = summaryToPoints(bill.summary, compact ? 2 : 3);
  const connection = connectionPoint(bill.evidence_reason);
  if (connection) points.push(connection);
  const status = statusLabel(bill.status);
  const latest = bill.latest_action?.trim();
  if (latest) {
    points.push(`Latest action${bill.latest_action_date ? ` (${dateLabel(bill.latest_action_date)})` : ''}: ${latest.replace(/[.\s]+$/, '')}.`);
  } else if (status) {
    points.push(`Current status: ${status}.`);
  }
  return points.slice(0, compact ? 4 : 5);
}

function voteKeyPoints(vote: PromiseEvidenceMatch['votes'][number], compact: boolean, personName: string) {
  const points = summaryToPoints(vote.ai_summary || vote.bill_summary, compact ? 1 : 2);
  const connection = connectionPoint(vote.evidence_reason);
  if (connection) points.push(connection);
  points.push(`${personName} voted ${vote.position}; the official result was ${vote.result}.`);
  return points.slice(0, compact ? 4 : 5);
}

function KeyPoints({ label, points }: { label: string; points: string[] }) {
  if (!points.length) return null;
  return <div className="mt-3 rounded-lg bg-black/15 px-3 py-2.5">
    <div className="text-[10px] font-black uppercase tracking-[.11em] text-sky-300">Key points</div>
    <ul aria-label={label} className="mb-0 mt-2 space-y-1.5 pl-4 text-xs leading-5 text-slate-300 marker:text-sky-400">
      {points.map((point, index) => <li key={`${index}-${point}`}>{point}</li>)}
    </ul>
  </div>;
}

function StrengthBadge({ value }: { value: 'Direct' | 'Supporting' }) {
  return <span className={`rounded-full border px-2 py-0.5 text-[10px] font-black uppercase tracking-[.1em] ${value === 'Direct' ? 'border-emerald-400/30 bg-emerald-400/10 text-emerald-200' : 'border-sky-400/30 bg-sky-400/10 text-sky-200'}`}>{value}</span>;
}

function DispositionBadge({ value }: { value: 'Supports' | 'Contradicts' | 'Related' }) {
  const classes = value === 'Supports'
    ? 'border-emerald-400/30 bg-emerald-400/10 text-emerald-200'
    : value === 'Contradicts'
      ? 'border-red-400/30 bg-red-400/10 text-red-200'
      : 'border-slate-400/30 bg-slate-400/10 text-slate-300';
  return <span className={`rounded-full border px-2 py-0.5 text-[10px] font-black uppercase tracking-[.1em] ${classes}`}>{value}</span>;
}

function AssessmentSummary({ evidence }: { evidence: PromiseEvidenceMatch }) {
  const { assessment } = evidence;
  const classes = assessment.status === 'Supports promise'
    ? 'border-emerald-400/25 bg-emerald-400/[.08]'
    : assessment.status === 'Contradicts promise'
      ? 'border-red-400/25 bg-red-400/[.08]'
      : assessment.status === 'Mixed record'
        ? 'border-amber-400/25 bg-amber-400/[.08]'
        : 'border-slate-400/20 bg-white/[.03]';
  const titleClasses = assessment.status === 'Supports promise'
    ? 'text-emerald-200'
    : assessment.status === 'Contradicts promise'
      ? 'text-red-200'
      : assessment.status === 'Mixed record'
        ? 'text-amber-200'
        : 'text-slate-300';

  return <div className={`m-4 rounded-xl border p-4 sm:m-5 ${classes}`}>
    <div className="flex flex-wrap items-center justify-between gap-3">
      <div>
        <div className="text-[10px] font-black uppercase tracking-[.12em] text-slate-400">Legislative action assessment</div>
        <div className={`mt-1 text-lg font-black ${titleClasses}`}>{assessment.status}</div>
      </div>
      {assessment.alignment_percent !== null && <div className="rounded-xl bg-black/20 px-3 py-2 text-center">
        <strong className="block text-xl text-white">{assessment.alignment_percent}%</strong>
        <span className="text-[10px] font-bold uppercase tracking-[.08em] text-slate-400">action alignment</span>
      </div>}
    </div>
    <p className="mb-0 mt-3 text-xs leading-5 text-slate-300">{assessment.explanation}</p>
    <div className="mt-3 flex flex-wrap gap-2 text-[11px] font-bold">
      <span className="rounded-full bg-emerald-400/10 px-2.5 py-1 text-emerald-200">{assessment.supporting_actions} supportive</span>
      <span className="rounded-full bg-red-400/10 px-2.5 py-1 text-red-200">{assessment.contradicting_actions} contradictory</span>
      <span className="rounded-full bg-white/[.06] px-2.5 py-1 text-slate-300">{assessment.related_actions} related / procedural</span>
    </div>
  </div>;
}

function EvidenceReviewProcess({ evidence, compact }: { evidence: PromiseEvidenceMatch; compact: boolean }) {
  const process = evidence.process;
  if (!process?.discovered) return null;
  return <div className="border-b border-white/10 bg-white/[.025] p-4 sm:p-5">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <div className="text-[10px] font-black uppercase tracking-[.12em] text-amber-300">Evidence review process</div>
      <span className="text-[11px] font-bold text-slate-400">{process.reviewed} of {process.discovered} candidates reviewed</span>
    </div>
    <div className={`mt-3 grid gap-2 ${compact ? 'grid-cols-2' : 'grid-cols-2 sm:grid-cols-4'}`}>
      <div className="rounded-lg bg-white/[.05] px-3 py-2"><strong className="block text-base text-white">{process.discovered}</strong><span className="text-[10px] uppercase text-slate-400">Discovered</span></div>
      <div className="rounded-lg bg-emerald-400/[.08] px-3 py-2"><strong className="block text-base text-emerald-200">{process.approved}</strong><span className="text-[10px] uppercase text-slate-400">Approved</span></div>
      <div className="rounded-lg bg-red-400/[.08] px-3 py-2"><strong className="block text-base text-red-200">{process.rejected}</strong><span className="text-[10px] uppercase text-slate-400">Excluded</span></div>
      <div className="rounded-lg bg-amber-400/[.08] px-3 py-2"><strong className="block text-base text-amber-200">{process.pending}</strong><span className="text-[10px] uppercase text-slate-400">Awaiting review</span></div>
    </div>
    {!compact && <p className="mb-0 mt-3 text-xs leading-5 text-slate-400">{process.rule} Discovery matches are never treated as proof on their own.</p>}
  </div>;
}

export default function PromisePublicRecord({ evidence, loading = false, compact = false, personName = 'The candidate', showEmpty = false }: Props) {
  if (loading) {
    return <section aria-label="Related public record" className="mt-5 rounded-2xl border border-white/10 bg-black/20 p-4"><p className="m-0 text-sm text-slate-400">Finding related bills and recorded votes.</p></section>;
  }
  if (!evidence || (!evidence.bills.length && !evidence.votes.length)) {
    if (!showEmpty) return null;
    return <section aria-label="Promise evidence status" className="mt-5 overflow-hidden rounded-2xl border border-white/10 bg-black/20">
      {evidence && <EvidenceReviewProcess evidence={evidence} compact={compact} />}
      <div className="p-4">
        <p className="m-0 text-sm font-bold text-slate-200">No approved legislative action yet.</p>
        <p className="mb-0 mt-1 text-xs leading-5 text-slate-400">This does not mean the commitment was kept or broken. Broad topic matches remain pending or excluded until their direction is reviewed.</p>
      </div>
    </section>;
  }

  const bills = compact ? evidence.bills.slice(0, 3) : evidence.bills;
  const votes = compact ? evidence.votes.slice(0, 2) : evidence.votes;

  return <section aria-label="Related public record" className="mt-5 overflow-hidden rounded-2xl border border-sky-400/20 bg-[#09111d]">
    <div className="border-b border-white/10 p-4 sm:p-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2"><Scale className="h-4 w-4 text-sky-300" /><h4 className="m-0 text-sm font-black text-white">Evidence connected to this commitment</h4></div>
        <span className="text-xs font-bold text-slate-400">{evidence.bills.length} {evidence.bills.length === 1 ? 'bill' : 'bills'} / {evidence.votes.length} recorded {evidence.votes.length === 1 ? 'vote' : 'votes'}</span>
      </div>
      <p className="mb-0 mt-2 text-xs leading-5 text-slate-400">Support or contradiction describes the direction of this individual action. It does not by itself determine the final kept-or-broken verdict.</p>
    </div>

    <EvidenceReviewProcess evidence={evidence} compact={compact} />

    <AssessmentSummary evidence={evidence} />

    {bills.length > 0 && <div className="border-b border-white/10 p-4 sm:p-5">
      <div className="mb-3 flex items-center gap-2 text-[11px] font-black uppercase tracking-[.12em] text-slate-400"><FileText className="h-4 w-4" />Sponsored and cosponsored bills</div>
      <div className="space-y-3">{bills.map((bill) => <div key={`${bill.bill_id}-${bill.role}`} className="rounded-xl border border-white/8 bg-white/[.035] p-3">
        <div className="flex flex-wrap items-center gap-2"><span className="rounded-full bg-white/[.07] px-2 py-0.5 text-[10px] font-black uppercase tracking-[.08em] text-slate-200">{isSponsorRole(bill.role) ? 'Sponsor' : 'Cosponsor'}</span><StrengthBadge value={bill.evidence_strength} /><DispositionBadge value={bill.evidence_disposition} /><span className="text-[11px] font-bold uppercase text-slate-500">{bill.bill_id}</span></div>
        <Link to={`/politics/bill/${encodeURIComponent(bill.bill_id)}`} className="mt-2 block text-sm font-black leading-5 text-white no-underline hover:text-sky-200">{bill.title}</Link>
        <KeyPoints label={`Key points for ${bill.title}`} points={billKeyPoints(bill, compact)} />
      </div>)}</div>
    </div>}

    {votes.length > 0 && <div className="p-4 sm:p-5">
      <div className="mb-3 flex items-center gap-2 text-[11px] font-black uppercase tracking-[.12em] text-slate-400"><Vote className="h-4 w-4" />Recorded votes</div>
      <div className="space-y-3">{votes.map((vote) => <div key={vote.vote_id} className="rounded-xl border border-white/8 bg-white/[.035] p-3">
        <div className="flex flex-wrap items-center gap-2"><span className={`rounded-full px-2 py-0.5 text-[10px] font-black uppercase tracking-[.08em] ${vote.position === 'Yea' ? 'bg-emerald-400/12 text-emerald-200' : vote.position === 'Nay' ? 'bg-red-400/12 text-red-200' : 'bg-white/[.07] text-slate-300'}`}>{vote.position}</span><StrengthBadge value={vote.evidence_strength} /><DispositionBadge value={vote.evidence_disposition} />{vote.vote_date && <span className="text-[11px] text-slate-500">{dateLabel(vote.vote_date)}</span>}</div>
        <Link to={`/politics/vote/${vote.vote_id}`} className="mt-2 block text-sm font-black leading-5 text-white no-underline hover:text-sky-200">{vote.question}</Link>
        {vote.bill_title && <p className="mb-0 mt-1 text-xs font-semibold leading-5 text-slate-300">{vote.bill_title}</p>}
        <KeyPoints label={`Key points for ${vote.question}`} points={voteKeyPoints(vote, compact, personName)} />
        {vote.bill_id && <Link to={`/politics/bill/${encodeURIComponent(vote.bill_id)}`} className="mt-2 inline-flex text-xs font-bold text-sky-300 no-underline hover:text-sky-200">View related bill</Link>}
      </div>)}</div>
    </div>}
  </section>;
}
