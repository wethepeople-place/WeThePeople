import { CheckCircle2, ExternalLink, GitMerge, LoaderCircle, ShieldCheck, XCircle } from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import { Link, Navigate } from 'react-router-dom';

import {
  fetchAgendaProposalReviewQueue,
  reviewAgendaProposal,
  type AgendaMergeTarget,
  type AgendaProposal,
} from '../api/civic';
import { useAuth } from '../contexts/AuthContext';

type Decision = 'approved' | 'merged' | 'rejected';

export default function AgendaProposalModerationPage() {
  const { user, loading: authLoading } = useAuth();
  const [items, setItems] = useState<AgendaProposal[]>([]);
  const [mergeTargets, setMergeTargets] = useState<AgendaMergeTarget[]>([]);
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [targets, setTargets] = useState<Record<string, string>>({});
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  const load = useCallback(() => {
    if (user?.role !== 'admin') return;
    setLoading(true);
    setError('');
    fetchAgendaProposalReviewQueue()
      .then((result) => {
        setItems(result.items);
        setMergeTargets(result.merge_targets);
      })
      .catch((reason) => setError(reason instanceof Error ? reason.message : 'Agenda proposals could not load.'))
      .finally(() => setLoading(false));
  }, [user?.role]);

  useEffect(load, [load]);

  if (authLoading) return <main className="modern-theme-page min-h-screen bg-[#0B1326] p-8 text-[#DAE2FD]">Checking administrator access.</main>;
  if (!user) return <Navigate to={`/login?next=${encodeURIComponent('/admin/agenda-proposals')}`} replace />;
  if (user.role !== 'admin') return <Navigate to="/" replace />;

  const decide = async (proposal: AgendaProposal, decision: Decision) => {
    const reviewNote = (notes[proposal.slug] || '').trim();
    const targetIssueSlug = targets[proposal.slug] || '';
    if (reviewNote.length < 3) {
      setError('Add a short review note before making a decision.');
      return;
    }
    if (decision === 'merged' && !targetIssueSlug) {
      setError('Choose the existing agenda that should receive this proposal.');
      return;
    }

    setBusy(`${decision}-${proposal.slug}`);
    setError('');
    setNotice('');
    try {
      const reviewed = await reviewAgendaProposal(proposal.slug, {
        decision,
        review_note: reviewNote,
        ...(decision === 'merged' ? { target_issue_slug: targetIssueSlug } : {}),
      });
      setItems((current) => current.filter((item) => item.id !== proposal.id));
      const destination = reviewed.approved_issue_slug
        ? ` It now points to ${reviewed.approved_issue_slug.replaceAll('-', ' ')}.`
        : '';
      setNotice(`${proposal.title} was ${decision}.${destination}`);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'The review decision could not be saved.');
    } finally {
      setBusy('');
    }
  };

  return <main className="modern-theme-page min-h-screen bg-[#0B1326] px-4 py-10 text-[#DAE2FD] sm:px-6">
    <div className="mx-auto max-w-5xl">
      <header className="flex flex-col justify-between gap-4 sm:flex-row sm:items-start">
        <div>
          <p className="flex items-center gap-2 text-xs font-bold uppercase tracking-[.2em] text-[#F7BE1D]"><ShieldCheck className="h-4 w-4" />Administrator</p>
          <h1 className="mt-2 text-3xl font-black">Agenda proposal review</h1>
          <p className="mt-3 max-w-3xl leading-7 text-[#C3C6D7]">Approve a distinct permanent agenda, merge overlapping proposals into an existing agenda, or reject proposals with a recorded explanation.</p>
        </div>
        <button type="button" onClick={load} disabled={loading || Boolean(busy)} className="min-h-11 rounded-xl border border-[#434655] px-4 font-bold disabled:opacity-50">Refresh queue</button>
      </header>

      {notice && <p role="status" className="mt-6 rounded-xl border border-[#4FDBC8]/40 bg-[#4FDBC8]/10 p-4 text-[#4FDBC8]">{notice}</p>}
      {error && <p role="alert" className="mt-6 rounded-xl border border-[#FFB4AB]/50 bg-[#93000A]/35 p-4 text-[#FFDAD6]">{error}</p>}

      {loading ? <div className="mt-10 flex items-center gap-3 text-[#C3C6D7]"><LoaderCircle className="h-5 w-5 animate-spin" />Loading agenda proposals.</div> : items.length === 0 ? <section className="mt-8 rounded-2xl border border-[#434655] bg-[#131B2E] p-8">
        <CheckCircle2 className="h-8 w-8 text-[#4FDBC8]" />
        <h2 className="mt-3 text-xl font-bold">Nothing is waiting for review</h2>
        <p className="mt-2 text-[#C3C6D7]">New agenda proposals created from posts or creator uploads will appear here.</p>
      </section> : <div className="mt-8 space-y-6">
        {items.map((proposal) => <article key={proposal.id} className="rounded-2xl border border-[#434655] bg-[#131B2E] p-5 sm:p-6">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <span className="rounded-full bg-[#F7BE1D]/10 px-3 py-1 text-xs font-bold uppercase tracking-wider text-[#F7BE1D]">{proposal.support_count} {proposal.support_count === 1 ? 'supporter' : 'supporters'}</span>
            <span className="text-sm text-[#8D90A0]">Proposed by {proposal.author.display_name}</span>
          </div>
          <h2 className="mt-4 text-2xl font-black">{proposal.title}</h2>
          <p className="mt-2 leading-7 text-[#C3C6D7]">{proposal.summary}</p>
          <div className="mt-4 flex flex-wrap gap-3 text-sm font-bold">
            <Link to={`/agenda/proposals/${proposal.slug}`} target="_blank" className="inline-flex min-h-10 items-center gap-2 rounded-lg border border-[#434655] px-3 text-[#F7BE1D]"><ExternalLink className="h-4 w-4" />View proposal</Link>
            {proposal.source_post && <Link to={`/?post=${proposal.source_post.id}`} target="_blank" className="inline-flex min-h-10 items-center gap-2 rounded-lg border border-[#434655] px-3 text-[#F7BE1D]"><ExternalLink className="h-4 w-4" />View original post</Link>}
          </div>

          <label className="mt-5 block text-sm font-bold" htmlFor={`agenda-review-note-${proposal.id}`}>Review note</label>
          <textarea id={`agenda-review-note-${proposal.id}`} value={notes[proposal.slug] || ''} onChange={(event) => setNotes((current) => ({ ...current, [proposal.slug]: event.target.value }))} maxLength={1000} className="mt-2 min-h-24 w-full rounded-xl border border-[#434655] bg-[#0B1326] p-3 text-base" placeholder="Explain why this becomes a new agenda, joins an existing one, or is rejected." />

          <div className="mt-4 grid gap-3 md:grid-cols-[minmax(0,1fr)_auto] md:items-end">
            <label className="text-sm font-bold" htmlFor={`agenda-merge-target-${proposal.id}`}>Merge into an existing agenda
              <select id={`agenda-merge-target-${proposal.id}`} value={targets[proposal.slug] || ''} onChange={(event) => setTargets((current) => ({ ...current, [proposal.slug]: event.target.value }))} className="mt-2 min-h-11 w-full rounded-xl border border-[#434655] bg-[#0B1326] px-3 text-base font-normal">
                <option value="">Choose an agenda</option>
                {mergeTargets.map((target) => <option key={target.slug} value={target.slug}>{target.title}</option>)}
              </select>
            </label>
            <button type="button" disabled={Boolean(busy)} onClick={() => void decide(proposal, 'merged')} className="inline-flex min-h-11 items-center justify-center gap-2 rounded-xl border border-[#7DD3FC]/50 px-5 font-bold text-[#7DD3FC] disabled:opacity-50"><GitMerge className="h-4 w-4" />Merge</button>
          </div>

          <div className="mt-4 flex flex-col gap-3 border-t border-[#434655] pt-4 sm:flex-row">
            <button type="button" disabled={Boolean(busy)} onClick={() => void decide(proposal, 'approved')} className="inline-flex min-h-11 items-center justify-center gap-2 rounded-xl bg-[#4FDBC8] px-5 font-bold text-[#071915] disabled:opacity-50"><CheckCircle2 className="h-4 w-4" />Approve as new agenda</button>
            <button type="button" disabled={Boolean(busy)} onClick={() => void decide(proposal, 'rejected')} className="inline-flex min-h-11 items-center justify-center gap-2 rounded-xl border border-[#FFB4AB]/50 px-5 font-bold text-[#FFB4AB] disabled:opacity-50"><XCircle className="h-4 w-4" />Reject proposal</button>
          </div>
        </article>)}
      </div>}
    </div>
  </main>;
}
