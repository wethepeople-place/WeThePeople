import { useAuth } from '../contexts/AuthContext';
import { useEffect, useMemo, useState } from 'react';
import { ChevronDown, ExternalLink, FileQuestion, Scale, UsersRound } from 'lucide-react';
import { Link } from 'react-router-dom';
import {
  fetchPromiseCommunityReview,
  voteOnPromiseEvidence,
  type CommunityEvidenceChoice,
  type CommunityEvidenceItem,
} from '../api/civic';

const CHOICES: Array<{ value: CommunityEvidenceChoice; label: string }> = [
  { value: 'supports', label: 'Supports' },
  { value: 'contradicts', label: 'Contradicts' },
  { value: 'related', label: 'Related / unclear' },
  { value: 'irrelevant', label: 'Not relevant' },
];

function evidenceSummaryBullets(summary: string, title: string) {
  let cleaned = summary.replace(/\s+/g, ' ').trim();
  if (cleaned.toLowerCase().startsWith(title.toLowerCase())) {
    cleaned = cleaned.slice(title.length).replace(/^[:.\-\s]+/, '');
  }
  const protectedSummary = cleaned
    .replace(/\b([A-Z])\.([A-Z])\./g, '$1§$2§')
    .replace(/\bSec\./g, 'Sec§')
    .replace(/\be\.g\./gi, 'e§g§')
    .replace(/\bi\.e\./gi, 'i§e§');
  const sentences = protectedSummary
    .split(/(?<=[.!?])\s+(?=[A-Z0-9(])/)
    .map((sentence) => sentence
      .replace(/\b([A-Z])§([A-Z])§/g, '$1.$2.')
      .replace(/\bSec§/g, 'Sec.')
      .replace(/\be§g§/g, 'e.g.')
      .replace(/\bi§e§/g, 'i.e.')
      .trim())
    .filter((sentence) => sentence.length > 10);

  return (sentences.length ? sentences : [cleaned]).slice(0, 3).map((sentence) => (
    sentence.length > 180 ? `${sentence.slice(0, 177).trimEnd()}...` : sentence
  ));
}

function EvidenceCard({
  item,
  onVote,
  busy,
}: {
  item: CommunityEvidenceItem;
  onVote: (reviewId: number, choice: CommunityEvidenceChoice) => void;
  busy: boolean;
}) {
  const destination = item.evidence.destination;
  const summaryBullets = item.evidence.summary?.trim() ? evidenceSummaryBullets(item.evidence.summary, item.evidence.title) : [];
  return <article className="rounded-xl border border-[#2F3C53] bg-[#0A1220] p-4">
    <div className="flex flex-wrap items-center gap-2 text-[10px] font-black uppercase tracking-[.1em]">
      <span className="rounded-full bg-[#4D8EFF]/10 px-2 py-1 text-blue-200">{item.evidence_type === 'bill' ? 'Bill' : 'Recorded vote'}</span>
      {item.evidence.member_action && <span className="text-slate-400">{item.evidence.member_action}</span>}
    </div>
    <p className="mb-0 mt-3 text-[11px] font-black uppercase tracking-[.08em] text-[#F5C438]">Promise: {item.promise.title}</p>
    <h4 className="mt-2 text-sm font-black leading-5 text-white">{item.evidence.title}</h4>
    {summaryBullets.length > 0 && <ul className="mb-0 mt-2 space-y-1.5 pl-5 text-xs leading-5 text-slate-400">
      {summaryBullets.map((bullet, index) => <li key={`${item.review_id}-summary-${index}`}>{bullet}</li>)}
    </ul>}
    <div className="mt-3 flex flex-wrap gap-3">
      {destination && <Link to={destination} className="inline-flex items-center gap-1.5 text-xs font-black text-[#F5C438] no-underline">Open record <ExternalLink className="h-3.5 w-3.5" /></Link>}
      {item.evidence.source_url && <a href={item.evidence.source_url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1.5 text-xs font-black text-slate-300 no-underline">Official source <ExternalLink className="h-3.5 w-3.5" /></a>}
    </div>
    <div className="mt-4 border-t border-[#27334A] pt-3">
      <p className="m-0 text-xs font-black text-white">Does this action match the promise?</p>
      <div className="mt-2 grid grid-cols-2 gap-2 sm:grid-cols-4">
        {CHOICES.map((choice) => {
          const active = item.community.my_choice === choice.value;
          return <button
            key={choice.value}
            type="button"
            disabled={busy}
            aria-pressed={active}
            onClick={() => onVote(item.review_id, choice.value)}
            className={`min-h-10 rounded-lg border px-2 text-[11px] font-black transition disabled:opacity-50 ${active ? 'border-[#F5C438] bg-[#F5C438] text-[#070B12]' : 'border-[#3A465C] bg-[#111A2A] text-slate-200 hover:border-[#F5C438]'}`}
          >
            {choice.label}{item.community.total > 0 ? ` · ${item.community.counts[choice.value]}` : ''}
          </button>;
        })}
      </div>
      {item.community.total > 0 && <p className="mb-0 mt-2 text-[11px] text-slate-400">{item.community.total} community judgment{item.community.total === 1 ? '' : 's'}{item.community.leading_choice ? ` · ${item.community.consensus_percent}% currently say ${CHOICES.find((choice) => choice.value === item.community.leading_choice)?.label.toLowerCase()}` : ''}</p>}
    </div>
  </article>;
}

export default function CommunityPromiseReview({ personId }: { personId: string }) {
  const { isAuthenticated } = useAuth();
  const [items, setItems] = useState<CommunityEvidenceItem[]>([]);
  const [rule, setRule] = useState('');
  const [loading, setLoading] = useState(true);
  const [open, setOpen] = useState(false);
  const [showAll, setShowAll] = useState(false);
  const [busyReviewId, setBusyReviewId] = useState<number | null>(null);
  const [message, setMessage] = useState('');

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    fetchPromiseCommunityReview(personId)
      .then((response) => {
        if (cancelled) return;
        setItems(response.items);
        setRule(response.rule);
      })
      .catch(() => {
        if (!cancelled) setMessage('Community review is temporarily unavailable.');
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => { cancelled = true; };
  }, [personId]);

  const visible = useMemo(() => showAll ? items : items.slice(0, 3), [items, showAll]);

  const handleVote = async (reviewId: number, choice: CommunityEvidenceChoice) => {
    if (!isAuthenticated) {
      setMessage('Sign in to save your judgment.');
      return;
    }
    setBusyReviewId(reviewId);
    setMessage('');
    try {
      const response = await voteOnPromiseEvidence(reviewId, choice);
      setItems((current) => current.map((item) => item.review_id === reviewId
        ? { ...item, community: response.community }
        : item));
      setMessage(response.message);
    } catch (error) {
      setMessage(error instanceof Error ? error.message : 'Could not save your judgment.');
    } finally {
      setBusyReviewId(null);
    }
  };

  if (!loading && items.length === 0 && !message) return null;

  return <section className="mt-4 overflow-hidden rounded-xl border border-[#36506B] bg-[#101B2C]" aria-labelledby="community-review-heading">
    <button type="button" onClick={() => setOpen((value) => !value)} aria-expanded={open} className="flex w-full items-center gap-3 p-4 text-left">
      <span className="grid h-10 w-10 shrink-0 place-items-center rounded-full bg-[#4D8EFF]/15 text-blue-200"><UsersRound className="h-5 w-5" /></span>
      <span className="min-w-0 flex-1">
        <span className="block text-[10px] font-black uppercase tracking-[.14em] text-blue-200">Community review</span>
        <span id="community-review-heading" className="mt-1 block text-sm font-black text-white">{loading ? 'Loading unresolved evidence...' : `${items.length} records need human judgment`}</span>
        <span className="mt-1 block text-[11px] leading-4 text-slate-400">Help judge whether each bill or vote supports the campaign promise.</span>
      </span>
      <ChevronDown className={`h-5 w-5 shrink-0 text-slate-400 transition ${open ? 'rotate-180' : ''}`} />
    </button>

    {open && <div className="border-t border-[#36506B] p-4">
      <div className="flex items-start gap-3 rounded-xl border border-amber-300/20 bg-amber-300/[.06] p-3">
        <Scale className="mt-0.5 h-4 w-4 shrink-0 text-amber-200" />
        <p className="m-0 text-xs leading-5 text-slate-300"><strong className="text-white">Community opinion is separate from the official score.</strong> {rule || 'Editors can use the consensus as a review signal, but it cannot automatically mark a promise Kept or Broken.'}</p>
      </div>
      {message && <p className="mt-3 rounded-lg bg-white/[.05] p-3 text-xs text-slate-300">{message} {!isAuthenticated && <Link to="/login" className="ml-1 font-black text-[#F5C438]">Sign in</Link>}</p>}
      {!loading && items.length > 0 ? <div className="mt-4 space-y-3">{visible.map((item) => <EvidenceCard key={item.review_id} item={item} busy={busyReviewId === item.review_id} onVote={handleVote} />)}</div> : !loading ? <div className="mt-4 flex items-center gap-2 text-sm text-slate-400"><FileQuestion className="h-4 w-4" />No unresolved evidence remains.</div> : null}
      {items.length > 3 && <button type="button" onClick={() => setShowAll((value) => !value)} className="mt-4 min-h-10 rounded-lg border border-[#3A465C] px-4 text-xs font-black text-white">{showAll ? 'Show fewer' : `View more (${items.length - 3})`}</button>}
    </div>}
  </section>;
}
