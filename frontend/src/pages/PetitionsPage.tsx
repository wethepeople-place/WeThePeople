import { Search, Signature, Users } from 'lucide-react';
import { FormEvent, useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';

import { fetchPetitions, type PublicPetition } from '../api/civic';
import PetitionCard from '../components/PetitionCard';
import { newPetitionPath, petitionSearchFromParams } from '../lib/petitionSearch';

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

  return <main className="min-h-screen bg-[var(--color-bg)] px-4 pb-28 pt-8 text-[var(--color-text-1)] sm:px-8 sm:pt-12">
    <div className="mx-auto max-w-6xl">
      <header className="grid gap-6 border-b border-[var(--color-border)] pb-8 md:grid-cols-[1fr_auto] md:items-end">
        <div><p className="text-xs font-black uppercase tracking-[0.2em] text-[#A16D00]">ACT &middot; Community petitions</p><h1 className="mt-3 text-4xl font-black tracking-tight sm:text-5xl">{contextualSearch ? `Petitions for ${searchState.query || searchState.topicSlug}` : 'Turn support into pressure.'}</h1><p className="mt-4 max-w-3xl text-lg leading-8 text-[var(--color-text-2)]">Propose a clear action, gather verified support, organize neighbors, deliver it to the target, and document what happens next.</p></div>
        <Link to={newPetitionPath(searchState.topicSlug, searchState.query)} className="inline-flex min-h-12 items-center justify-center gap-2 rounded-xl bg-[#F2B84B] px-5 font-black text-[#070B14] hover:bg-[#FFD37B]"><Users className="h-5 w-5" />Start a petition</Link>
      </header>

      <form onSubmit={search} className="mt-8 flex gap-2" role="search">
        <label className="sr-only" htmlFor="petition-search">Search petitions</label>
        <input id="petition-search" value={query} onChange={(event) => setQuery(event.target.value)} minLength={2} maxLength={100} className="min-h-12 min-w-0 flex-1 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] px-4 text-[var(--color-text-1)] placeholder:text-[var(--color-text-3)]" placeholder="Search by issue, target, or petition title" />
        <button className="inline-flex min-h-12 items-center gap-2 rounded-xl border border-[#F2B84B]/50 px-4 font-bold text-[#F2B84B]"><Search className="h-4 w-4" />Search</button>
      </form>

      {error && <p role="alert" className="mt-8 rounded-xl border border-red-400/30 bg-red-400/10 p-4 text-red-200">{error}</p>}
      {loading ? <p className="mt-10 text-[var(--color-text-2)]">Loading petitions.</p> : items.length === 0 ? <section className="mt-10 rounded-2xl border border-[var(--color-border)] bg-[var(--color-surface)] p-8 text-center"><Signature className="mx-auto h-9 w-9 text-[#A16D00]" /><h2 className="mt-4 text-2xl font-bold">No matching petitions yet</h2><p className="mt-2 text-[var(--color-text-2)]">Be the first to propose a focused, achievable action.</p>{contextualSearch && <Link to={newPetitionPath(searchState.topicSlug, searchState.query)} className="mt-5 inline-flex min-h-11 items-center justify-center rounded-xl bg-[#F2B84B] px-5 font-black text-[#070B14] hover:bg-[#FFD37B]">Start a {searchState.query || searchState.topicSlug} petition</Link>}</section> : <section aria-label="Open community petitions" className="mt-8 grid gap-5 lg:grid-cols-2">{items.map((petition) => <PetitionCard key={petition.id} petition={petition} />)}</section>}

      <p className="mt-10 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-4 text-sm leading-6 text-[var(--color-text-2)]">Signatures here record community support. They are not official ballot, recall, referendum, or candidate filing signatures.</p>
    </div>
  </main>;
}

