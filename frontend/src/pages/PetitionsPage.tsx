import { Search, Signature, Users } from 'lucide-react';
import { FormEvent, useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';

import { fetchPetitions, type PublicPetition } from '../api/civic';
import { newPetitionPath, petitionSearchFromParams } from '../lib/petitionSearch';

const statusLabel: Record<string, string> = {
  open: 'Open', delivered: 'Delivered', response_received: 'Response received',
  won: 'Won', partially_won: 'Partially won', closed: 'Closed',
};

function PetitionCard({ petition }: { petition: PublicPetition }) {
  const progress = Math.min(100, Math.round((petition.signature_count / petition.signature_goal) * 100));
  return <article className="rounded-2xl border border-[#2A3A52] bg-[#0D1626] p-5 shadow-lg shadow-black/20 sm:p-6">
    <div className="flex flex-wrap items-center justify-between gap-2 text-xs font-bold uppercase tracking-[0.12em]">
      <span className="rounded-full bg-[#F2B84B]/10 px-3 py-1 text-[#F2B84B]">{statusLabel[petition.status] || petition.status}</span>
      <span className="text-[#7F8DA3]">{petition.scope}{petition.geography ? ` � ${petition.geography}` : ''}</span>
    </div>
    <h2 className="mt-4 text-xl font-extrabold leading-7 text-white sm:text-2xl"><Link className="hover:text-[#F2B84B]" to={`/act/petitions/${petition.id}`}>{petition.title}</Link></h2>
    <p className="mt-3 leading-7 text-[#B9C4D5]">{petition.summary}</p>
    <p className="mt-4 text-sm text-[#95A3B8]"><span className="font-bold text-[#D9E1ED]">Petitioning:</span> {petition.target_name}</p>
    <div className="mt-5 h-2 overflow-hidden rounded-full bg-[#253249]" aria-label={`${progress}% of signature goal`}><div className="h-full rounded-full bg-[#F2B84B]" style={{ width: `${progress}%` }} /></div>
    <div className="mt-3 flex items-center justify-between gap-3 text-sm">
      <span className="inline-flex items-center gap-2 font-bold text-white"><Signature className="h-4 w-4 text-[#F2B84B]" />{petition.signature_count.toLocaleString()} signatures</span>
      <span className="text-[#95A3B8]">Goal {petition.signature_goal.toLocaleString()}</span>
    </div>
    <Link to={`/act/petitions/${petition.id}`} className="mt-5 inline-flex min-h-11 w-full items-center justify-center rounded-xl bg-[#F2B84B] px-4 font-black text-[#070B14] hover:bg-[#FFD37B]">View and sign petition</Link>
  </article>;
}

export default function PetitionsPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const searchState = petitionSearchFromParams(searchParams);
  const [items, setItems] = useState<PublicPetition[]>([]);
  const [query, setQuery] = useState(searchState.query);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    const current = petitionSearchFromParams(searchParams);
    setQuery(current.query);
    setLoading(true);
    setError('');
    fetchPetitions(current.topicSlug ? { issue_slug: current.topicSlug } : current.query ? { q: current.query } : undefined)
      .then((result) => setItems(result.items))
      .catch((reason) => setError(reason instanceof Error ? reason.message : 'Petitions could not be loaded.'))
      .finally(() => setLoading(false));
  }, [searchParams]);

  const search = (event: FormEvent) => {
    event.preventDefault();
    const nextQuery = query.trim();
    setSearchParams(nextQuery ? { q: nextQuery } : {});
  };
  const contextualSearch = Boolean(searchState.topicSlug || searchState.query);

  return <main className="min-h-screen bg-[#070B14] px-4 pb-28 pt-8 text-white sm:px-8 sm:pt-12">
    <div className="mx-auto max-w-6xl">
      <header className="grid gap-6 border-b border-[#2A3A52] pb-8 md:grid-cols-[1fr_auto] md:items-end">
        <div><p className="text-xs font-black uppercase tracking-[0.2em] text-[#F2B84B]">ACT &middot; Community petitions</p><h1 className="mt-3 text-4xl font-black tracking-tight sm:text-5xl">{contextualSearch ? `Petitions for ${searchState.query || searchState.topicSlug}` : 'Turn support into pressure.'}</h1><p className="mt-4 max-w-3xl text-lg leading-8 text-[#A8B4C7]">Propose a clear action, gather verified support, organize neighbors, deliver it to the target, and document what happens next.</p></div>
        <Link to={newPetitionPath(searchState.topicSlug, searchState.query)} className="inline-flex min-h-12 items-center justify-center gap-2 rounded-xl bg-[#F2B84B] px-5 font-black text-[#070B14] hover:bg-[#FFD37B]"><Users className="h-5 w-5" />Start a petition</Link>
      </header>

      <form onSubmit={search} className="mt-8 flex gap-2" role="search">
        <label className="sr-only" htmlFor="petition-search">Search petitions</label>
        <input id="petition-search" value={query} onChange={(event) => setQuery(event.target.value)} minLength={2} maxLength={100} className="min-h-12 min-w-0 flex-1 rounded-xl border border-[#34435C] bg-[#0D1626] px-4 text-white placeholder:text-[#738299]" placeholder="Search by issue, target, or petition title" />
        <button className="inline-flex min-h-12 items-center gap-2 rounded-xl border border-[#F2B84B]/50 px-4 font-bold text-[#F2B84B]"><Search className="h-4 w-4" />Search</button>
      </form>

      {error && <p role="alert" className="mt-8 rounded-xl border border-red-400/30 bg-red-400/10 p-4 text-red-200">{error}</p>}
      {loading ? <p className="mt-10 text-[#A8B4C7]">Loading petitions.</p> : items.length === 0 ? <section className="mt-10 rounded-2xl border border-[#2A3A52] bg-[#0D1626] p-8 text-center"><Signature className="mx-auto h-9 w-9 text-[#F2B84B]" /><h2 className="mt-4 text-2xl font-bold">No matching petitions yet</h2><p className="mt-2 text-[#A8B4C7]">Be the first to propose a focused, achievable action.</p>{contextualSearch && <Link to={newPetitionPath(searchState.topicSlug, searchState.query)} className="mt-5 inline-flex min-h-11 items-center justify-center rounded-xl bg-[#F2B84B] px-5 font-black text-[#070B14] hover:bg-[#FFD37B]">Start a {searchState.query || searchState.topicSlug} petition</Link>}</section> : <section aria-label="Open community petitions" className="mt-8 grid gap-5 lg:grid-cols-2">{items.map((petition) => <PetitionCard key={petition.id} petition={petition} />)}</section>}

      <p className="mt-10 rounded-xl border border-[#34435C] bg-[#0D1626] p-4 text-sm leading-6 text-[#95A3B8]">Signatures here record community support. They are not official ballot, recall, referendum, or candidate filing signatures.</p>
    </div>
  </main>;
}

