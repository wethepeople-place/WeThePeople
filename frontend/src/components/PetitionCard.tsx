import { Signature } from 'lucide-react';
import { Link } from 'react-router-dom';

import type { PublicPetition } from '../api/civic';

const statusLabel: Record<string, string> = {
  open: 'Open', delivered: 'Delivered', response_received: 'Response received',
  won: 'Won', partially_won: 'Partially won', closed: 'Closed',
};

export default function PetitionCard({ petition }: { petition: PublicPetition }) {
  const progress = Math.min(100, Math.round((petition.signature_count / petition.signature_goal) * 100));
  return <article className="rounded-2xl border border-[var(--color-border)] bg-[var(--color-surface)] p-5 shadow-lg shadow-black/10 sm:p-6">
    <div className="flex flex-wrap items-center justify-between gap-2 text-xs font-bold uppercase tracking-[0.12em]">
      <span className="rounded-full bg-[#F2B84B]/10 px-3 py-1 text-[#F2B84B]">{statusLabel[petition.status] || petition.status}</span>
      <span className="text-[#7F8DA3]">{petition.scope}{petition.geography ? <>&nbsp;&middot; {petition.geography}</> : null}</span>
    </div>
    <h2 className="mt-4 text-xl font-extrabold leading-7 text-[var(--color-text-1)] sm:text-2xl"><Link className="hover:text-[#A16D00]" to={`/act/petitions/${petition.id}`}>{petition.title}</Link></h2>
    <p className="mt-3 leading-7 text-[var(--color-text-2)]">{petition.summary}</p>
    <p className="mt-4 text-sm text-[var(--color-text-2)]"><span className="font-bold text-[var(--color-text-1)]">Petitioning:</span> {petition.target_name}</p>
    <div className="mt-5 h-2 overflow-hidden rounded-full bg-[var(--color-surface-2)]" aria-label={`${progress}% of signature goal`}><div className="h-full rounded-full bg-[#F2B84B]" style={{ width: `${progress}%` }} /></div>
    <div className="mt-3 flex items-center justify-between gap-3 text-sm">
      <span className="inline-flex items-center gap-2 font-bold text-[var(--color-text-1)]"><Signature className="h-4 w-4 text-[#A16D00]" />{petition.signature_count.toLocaleString()} signatures</span>
      <span className="text-[var(--color-text-2)]">Goal {petition.signature_goal.toLocaleString()}</span>
    </div>
    <Link to={`/act/petitions/${petition.id}`} className="mt-5 inline-flex min-h-11 w-full items-center justify-center rounded-xl bg-[#F2B84B] px-4 font-black text-[#070B14] hover:bg-[#FFD37B]">View and sign petition</Link>
  </article>;
}
