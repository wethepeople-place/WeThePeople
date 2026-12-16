import { ArrowLeft, CheckCircle2, LoaderCircle, Users } from 'lucide-react';
import { useEffect, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';

import {
  fetchAgendaProposal,
  updateAgendaProposalSupport,
  type AgendaProposal,
} from '../api/civic';
import { useAuth } from '../contexts/AuthContext';

export default function AgendaProposalPage() {
  const { slug = '' } = useParams();
  const navigate = useNavigate();
  const { isAuthenticated } = useAuth();
  const [proposal, setProposal] = useState<AgendaProposal | null>(null);
  const [loading, setLoading] = useState(true);
  const [supporting, setSupporting] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError('');
    fetchAgendaProposal(slug)
      .then((item) => { if (active) setProposal(item); })
      .catch((reason) => { if (active) setError(reason instanceof Error ? reason.message : 'The proposal could not be loaded.'); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [slug]);

  const toggleSupport = async () => {
    if (!proposal) return;
    if (!isAuthenticated) {
      navigate(`/login?next=${encodeURIComponent(`/agenda/proposals/${proposal.slug}`)}`);
      return;
    }
    setSupporting(true);
    setError('');
    try {
      setProposal(await updateAgendaProposalSupport(proposal.slug, !proposal.viewer_supports));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Your support could not be updated.');
    } finally {
      setSupporting(false);
    }
  };

  if (loading) return <main className="min-h-screen bg-[#080E1A] px-4 py-16 text-[#F1F5F9]"><div className="mx-auto flex max-w-3xl items-center justify-center gap-3"><LoaderCircle className="h-5 w-5 animate-spin text-[#F5B800]" />Loading proposed agenda…</div></main>;

  if (!proposal) return <main className="min-h-screen bg-[#080E1A] px-4 py-16 text-[#F1F5F9]"><div className="mx-auto max-w-3xl rounded-xl border border-[#F87171]/40 bg-[#161C28] p-6"><h1 className="text-xl font-bold">Proposed agenda unavailable</h1><p className="mt-3 text-[#FCA5A5]">{error || 'This proposal was not found.'}</p><Link to="/agenda" className="mt-5 inline-flex items-center gap-2 font-bold text-[#F5B800]"><ArrowLeft className="h-4 w-4" />Back to Agenda</Link></div></main>;

  const approved = proposal.status === 'approved' && proposal.approved_issue_slug;
  const merged = proposal.status === 'merged' && proposal.approved_issue_slug;
  const statusLabel = proposal.status === 'proposed' ? 'Community proposal' : proposal.status === 'approved' ? 'Approved agenda' : proposal.status === 'merged' ? 'Merged with another agenda' : 'Not approved';

  return <main className="min-h-screen bg-[#080E1A] px-4 py-10 text-[#F1F5F9] sm:py-14">
    <div className="mx-auto max-w-3xl">
      <Link to="/agenda" className="inline-flex min-h-11 items-center gap-2 font-bold text-[#F5B800]"><ArrowLeft className="h-4 w-4" />Back to Agenda</Link>

      <article className="mt-5 overflow-hidden rounded-2xl border border-[#263042] bg-[#161C28] shadow-[0_20px_60px_rgba(0,0,0,.28)]">
        <header className="border-b border-[#263042] p-5 sm:p-8">
          <div className="flex flex-wrap items-center gap-3">
            <span className={`rounded-full px-3 py-1 text-xs font-bold uppercase tracking-[0.08em] ${approved ? 'bg-[#22C55E]/15 text-[#86EFAC]' : 'bg-[#F5B800]/15 text-[#F5B800]'}`}>{statusLabel}</span>
            <span className="text-sm text-[#94A3B8]">Proposed by {proposal.author.display_name}</span>
          </div>
          <h1 className="mt-5 text-3xl font-black leading-tight sm:text-5xl">{proposal.title}</h1>
          <p className="mt-5 text-base leading-7 text-[#DDE2F4] sm:text-lg">{proposal.summary}</p>
        </header>

        {approved ? <section className="p-5 sm:p-8">
          <div className="rounded-xl border border-[#22C55E]/35 bg-[#102A1A] p-5">
            <div className="flex items-center gap-3 font-bold text-[#86EFAC]"><CheckCircle2 className="h-5 w-5" />This proposal is now a Community-added agenda.</div>
            <Link to={`/issues/${proposal.approved_issue_slug}`} className="mt-5 inline-flex min-h-11 items-center rounded-lg bg-[#F5B800] px-5 font-bold text-[#080E1A]">Open the full agenda</Link>
          </div>
        </section> : merged ? <section className="p-5 sm:p-8">
          <div className="rounded-xl border border-[#38BDF8]/35 bg-[#10243A] p-5">
            <div className="flex items-center gap-3 font-bold text-[#7DD3FC]"><CheckCircle2 className="h-5 w-5" />This proposal was combined with an existing agenda.</div>
            {proposal.review_note && <p className="mt-3 text-sm leading-6 text-[#DDE2F4]">{proposal.review_note}</p>}
            <Link to={`/issues/${proposal.approved_issue_slug}`} className="mt-5 inline-flex min-h-11 items-center rounded-lg bg-[#F5B800] px-5 font-bold text-[#080E1A]">Open the combined agenda</Link>
          </div>
        </section> : proposal.status === 'proposed' ? <section className="p-5 sm:p-8">
          <div className="flex flex-col gap-5 rounded-xl border border-[#334155] bg-[#0D131F] p-5 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <div className="flex items-center gap-2 text-2xl font-black"><Users className="h-6 w-6 text-[#F5B800]" />{proposal.support_count}</div>
              <p className="mt-1 text-sm text-[#94A3B8]">community {proposal.support_count === 1 ? 'supporter' : 'supporters'}</p>
            </div>
            <button type="button" disabled={supporting} onClick={() => void toggleSupport()} className={`min-h-12 rounded-lg px-6 font-bold outline-none focus-visible:ring-2 focus-visible:ring-[#38BDF8] disabled:opacity-60 ${proposal.viewer_supports ? 'border border-[#475569] bg-[#242D3F] text-white' : 'bg-[#F5B800] text-[#080E1A] hover:bg-[#FFCA28]'}`}>{supporting ? 'Updating…' : proposal.viewer_supports ? 'Remove my support' : 'Support this agenda'}</button>
          </div>
          <p className="mt-4 text-sm leading-6 text-[#94A3B8]">Community support helps reviewers see which new topics deserve a permanent agenda. Similar proposals may be combined.</p>
        </section> : <section className="p-5 sm:p-8"><p className="rounded-xl border border-[#475569] bg-[#0D131F] p-5 text-[#DDE2F4]">{proposal.review_note || 'This proposal has completed review.'}</p></section>}

        {proposal.source_post && <section className="border-t border-[#263042] p-5 sm:p-8">
          <h2 className="text-lg font-bold">The post that introduced this agenda</h2>
          <blockquote className="mt-4 rounded-xl border-l-4 border-[#F5B800] bg-[#0D131F] p-5 leading-7 text-[#DDE2F4]">{proposal.source_post.body}</blockquote>
          <Link to={`/videos?post=${proposal.source_post.id}`} className="mt-4 inline-flex min-h-11 items-center font-bold text-[#F5B800]">View the original post</Link>
        </section>}

        {error && <p role="alert" className="mx-5 mb-5 rounded-lg border border-[#F87171]/40 bg-[#F87171]/10 p-3 text-sm text-[#FCA5A5] sm:mx-8 sm:mb-8">{error}</p>}
      </article>
    </div>
  </main>;
}
