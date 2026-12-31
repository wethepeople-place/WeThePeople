import { Plus, Search, Signature } from 'lucide-react';
import { FormEvent, useEffect, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';

import { fetchPetitions, type PublicPetition } from '../api/civic';
import PetitionCard from './PetitionCard';
import { newPetitionPath, petitionSearchFromParams, petitionSearchPath } from '../lib/petitionSearch';

export default function CommunityPetitions({ standalone = false }: { standalone?: boolean }) {
  const Heading = standalone ? 'h1' : 'h2';
  const location = useLocation();
  const navigate = useNavigate();
  const petitionContext = petitionSearchFromParams(new URLSearchParams(location.search));
  const [petitionQuery, setPetitionQuery] = useState(petitionContext.query);
  const [petitions, setPetitions] = useState<PublicPetition[]>([]);
  const filtered = Boolean(petitionContext.topicSlug || petitionContext.query);
  const showResults = standalone || filtered;
  const [petitionLoading, setPetitionLoading] = useState(showResults);
  const [petitionError, setPetitionError] = useState('');

  useEffect(() => {
    const current = petitionSearchFromParams(new URLSearchParams(location.search));
    setPetitionQuery(current.query);
    if (!showResults) {
      setPetitions([]);
      setPetitionLoading(false);
      setPetitionError('');
      return;
    }
    const controller = new AbortController();
    setPetitions([]);
    setPetitionLoading(true);
    setPetitionError('');
    fetchPetitions(current.topicSlug ? { issue_slug: current.topicSlug } : current.query ? { q: current.query } : undefined, controller.signal)
      .then((result) => { if (!controller.signal.aborted) setPetitions(result.items); })
      .catch((reason) => { if (!controller.signal.aborted) setPetitionError(reason instanceof Error ? reason.message : 'Petitions could not be loaded.'); })
      .finally(() => { if (!controller.signal.aborted) setPetitionLoading(false); });
    return () => controller.abort();
  }, [location.search, location.key, showResults]);

  const searchPetitions = (event: FormEvent) => {
    event.preventDefault();
    const nextQuery = petitionQuery.trim();
    if (standalone) {
      navigate(petitionSearchPath('', nextQuery));
      return;
    }
    navigate({ pathname: '/act', search: nextQuery ? `?q=${encodeURIComponent(nextQuery)}` : '', hash: '#act-option-petitions' }, { replace: true });
  };

  return <section id="act-option-petitions" aria-labelledby="petitions-heading" className="overflow-hidden rounded-2xl border border-[#745A22] bg-[var(--color-surface)] p-5 shadow-[0_24px_70px_rgba(0,0,0,0.25)] sm:p-7">
    <div className="flex flex-col gap-4 md:flex-row md:items-center md:justify-between">
      <div className="flex items-start gap-4">
        <span className="grid h-11 w-11 shrink-0 place-content-center rounded-xl bg-[#F2B84B] text-[#070B14]"><Signature className="h-5 w-5" aria-hidden="true" /></span>
        <div className="min-w-0">
          <p className="text-xs font-black uppercase tracking-[0.18em] text-[#F2B84B]">Community organizing</p>
          <Heading id="petitions-heading" className="mt-1 text-2xl font-extrabold sm:text-3xl">Community petitions</Heading>
        </div>
      </div>
      <Link
        to={newPetitionPath(petitionContext.topicSlug, petitionContext.query)}
        className="inline-flex min-h-12 shrink-0 items-center justify-center gap-2 rounded-xl bg-[#F2B84B] px-5 font-black text-[#070B14] hover:bg-[#FFD37B] focus-visible:ring-4 focus-visible:ring-[#F2B84B]/40"
      >
        <Plus className="h-5 w-5" aria-hidden="true" /> Create petition
      </Link>
    </div>

    <div className="mt-6 rounded-xl border border-[#3A465A] bg-[#0D1626] p-4 sm:p-5">
      <h3 className="font-extrabold text-white">Find an existing petition</h3>
      <form onSubmit={searchPetitions} className="mt-4 flex flex-col gap-2 sm:flex-row" role="search">
        <label className="sr-only" htmlFor="act-petition-search">Search petitions</label>
        <input id="act-petition-search" value={petitionQuery} onChange={(event) => setPetitionQuery(event.target.value)} minLength={2} maxLength={100} className="min-h-12 min-w-0 flex-1 rounded-xl border border-[#526078] bg-[#070B14] px-4 text-white placeholder:text-[#738299]" placeholder="Issue, target, or petition title" />
        <button type="submit" className="inline-flex min-h-12 items-center justify-center gap-2 rounded-xl bg-[#F2B84B] px-5 font-black text-[#070B14] hover:bg-[#FFD37B]"><Search className="h-4 w-4" />Search petitions</button>
      </form>
    </div>

    {petitionError && <p role="alert" className="mt-5 rounded-xl border border-red-400/30 bg-red-400/10 p-4 text-red-200">{petitionError}</p>}
    {showResults && petitionLoading && <p className="mt-6 text-[#BCC7D8]">Loading petitions.</p>}
    {showResults && !petitionLoading && !petitionError && petitions.length === 0 && <div role="status" className="mt-5 rounded-xl border border-[#3A465A] bg-[#0D1626] p-5 text-center">{filtered && <p className="text-xs font-black uppercase tracking-[0.16em] text-[#A8B4C7]">Search results</p>}<h3 className="mt-1 text-lg font-extrabold text-white">{filtered ? 'No matching petitions found' : 'No petitions yet'}</h3></div>}
    {showResults && !petitionLoading && !petitionError && petitions.length > 0 && <>
      <div className="mt-6">{filtered && <p className="text-xs font-black uppercase tracking-[0.16em] text-emerald-300">Search results</p>}<h3 className="mt-1 text-xl font-extrabold text-white">{filtered ? 'Matching petitions' : 'Published petitions'}</h3></div>
      <div className="mt-4 grid gap-5 lg:grid-cols-2" aria-label="Community petitions">{petitions.map((petition) => <PetitionCard key={petition.id} petition={petition} />)}</div>
      {!standalone && <Link to={petitionSearchPath(petitionContext.topicSlug, petitionContext.query || petitionQuery)} className="mt-5 inline-flex text-sm font-black text-[#F2B84B] hover:underline">View all petition results</Link>}
    </>}
    {filtered && !petitionLoading && !petitionError && <div className="mt-6 border-t border-[#3A465A] pt-6">
      <div className="rounded-xl border border-[#6B5730] bg-[#151A22] p-5 sm:p-6">
        <div><p className="text-xs font-black uppercase tracking-[0.16em] text-[#F2B84B]">{petitions.length > 0 ? 'None fit?' : 'No match found'}</p><h3 className="mt-1 text-xl font-bold">{petitions.length > 0 ? 'Start a different petition' : 'Start a focused petition'}</h3></div>
        <ul className="mt-4 grid gap-2 text-sm leading-6 text-[#A8B4C7]">
          <li className="flex gap-2"><span className="text-[#F2B84B]" aria-hidden="true">•</span><span>Name one clear action.</span></li>
          <li className="flex gap-2"><span className="text-[#F2B84B]" aria-hidden="true">•</span><span>Choose who can make the change.</span></li>
          <li className="flex gap-2"><span className="text-[#F2B84B]" aria-hidden="true">•</span><span>Invite others to support it.</span></li>
        </ul>
        <Link to={newPetitionPath(petitionContext.topicSlug, petitionContext.query)} className="mt-5 inline-flex min-h-12 w-full items-center justify-center rounded-xl bg-[#F2B84B] px-5 text-center font-black text-[#070B14] hover:bg-[#FFD37B] sm:w-auto">{petitions.length > 0 ? 'Start a different petition' : `Start a ${petitionContext.query || petitionContext.topicSlug} petition`}</Link>
      </div>
    </div>}
  </section>;
}
