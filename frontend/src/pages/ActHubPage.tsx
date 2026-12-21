import { ArrowDown, Flag, Search, Signature, Users, Vote } from 'lucide-react';
import { FormEvent, useEffect, useRef, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';

import { fetchPetitions, type PublicPetition } from '../api/civic';
import PetitionCard from '../components/PetitionCard';
import { newPetitionPath, petitionSearchFromParams, petitionSearchPath } from '../lib/petitionSearch';

export default function ActHubPage() {
  const electionsFrame = useRef<HTMLIFrameElement | null>(null);
  const representativesFrame = useRef<HTMLIFrameElement | null>(null);
  const [sharedZip, setSharedZip] = useState('');
  const [frameHeights, setFrameHeights] = useState({ elections: 560, representatives: 520 });
  const location = useLocation();
  const navigate = useNavigate();
  const petitionContext = petitionSearchFromParams(new URLSearchParams(location.search));
  const [petitionQuery, setPetitionQuery] = useState(petitionContext.query);
  const [petitions, setPetitions] = useState<PublicPetition[]>([]);
  const [petitionLoading, setPetitionLoading] = useState(false);
  const [petitionError, setPetitionError] = useState('');
  const [petitionSearched, setPetitionSearched] = useState(Boolean(petitionContext.topicSlug || petitionContext.query));

  useEffect(() => {
    const targetId = location.hash.slice(1);
    if (!targetId) return;
    document.getElementById(targetId)?.scrollIntoView({ block: 'start' });
  }, [location.hash]);

  useEffect(() => {
    const current = petitionSearchFromParams(new URLSearchParams(location.search));
    setPetitionQuery(current.query);
    if (!current.topicSlug && !current.query) {
      setPetitions([]);
      setPetitionSearched(false);
      setPetitionLoading(false);
      setPetitionError('');
      return;
    }
    let cancelled = false;
    setPetitionSearched(true);
    setPetitionLoading(true);
    setPetitionError('');
    fetchPetitions(current.topicSlug ? { issue_slug: current.topicSlug } : { q: current.query })
      .then((result) => { if (!cancelled) setPetitions(result.items); })
      .catch((reason) => { if (!cancelled) setPetitionError(reason instanceof Error ? reason.message : 'Petitions could not be loaded.'); })
      .finally(() => { if (!cancelled) setPetitionLoading(false); });
    return () => { cancelled = true; };
  }, [location.search]);

  const searchPetitions = (event: FormEvent) => {
    event.preventDefault();
    const nextQuery = petitionQuery.trim();
    navigate({ pathname: '/act', search: nextQuery ? `?q=${encodeURIComponent(nextQuery)}` : '', hash: '#act-option-petitions' }, { replace: true });
  };

  useEffect(() => {
    const receiveZip = (event: MessageEvent) => {
      if (event.origin !== window.location.origin) return;
      if (event.data?.type === 'wtp:act-frame-height') {
        const frame = event.data.frame === 'elections' ? 'elections' : event.data.frame === 'representatives' ? 'representatives' : null;
        if (!frame) return;
        const expectedSource = frame === 'elections' ? electionsFrame.current?.contentWindow : representativesFrame.current?.contentWindow;
        if (event.source !== expectedSource) return;
        const height = Math.max(320, Math.min(5000, Math.ceil(Number(event.data.height) || 0)));
        setFrameHeights((current) => current[frame] === height ? current : { ...current, [frame]: height });
        return;
      }
      if (event.data?.type === 'wtp:act-zip') {
        const zip = String(event.data.zip || '').replace(/\D/g, '').slice(0, 5);
        if (zip.length !== 5) return;
        setSharedZip(zip);
        representativesFrame.current?.contentWindow?.postMessage({ type: 'wtp:act-zip', zip }, window.location.origin);
      }
    };
    window.addEventListener('message', receiveZip);
    return () => window.removeEventListener('message', receiveZip);
  }, []);

  return <main className="modern-theme-page relative min-h-screen overflow-hidden bg-[#070B14] px-4 pb-32 pt-7 text-[#F8FAFC] sm:px-8 sm:pt-10">
    <div aria-hidden="true" className="pointer-events-none absolute inset-x-0 top-0 h-[600px] bg-[radial-gradient(circle_at_14%_0%,rgba(255,255,255,0.035),transparent_45%),radial-gradient(circle_at_92%_8%,rgba(197,160,40,0.12),transparent_30%)]" />
    <div className="relative mx-auto max-w-[1120px]">
      <header className="border-b border-[#2A3A52] pb-10 sm:pb-14">
        <div className="grid items-center gap-8 lg:grid-cols-12 lg:gap-12">
          <div className="lg:col-span-7">
            <div className="flex items-center gap-2 text-[11px] font-extrabold uppercase tracking-[0.2em]">
              <span className="text-[#F2B84B]">Civic action</span>
              <span className="text-[#60708A]" aria-hidden="true">&middot;</span>
              <h1 className="text-[#A8B4C7]">ACT</h1>
            </div>
            <p className="mt-6 text-[32px] font-extrabold leading-[38px] tracking-[-0.035em] text-[#F8FAFC] sm:text-[46px] sm:leading-[52px] lg:text-[56px] lg:leading-[62px]">
              Don&rsquo;t like what politicians decide?{' '}
              <span className="block text-[#F2B84B]">Change who gets to decide.</span>
            </p>
            <p className="mt-6 max-w-2xl text-lg font-semibold leading-7 text-[#F8FAFC] sm:text-xl sm:leading-8">If their agenda doesn&rsquo;t align with yours, vote them out.</p>
            <p className="mt-3 max-w-2xl text-base leading-7 text-[#A8B4C7]">Start or sign a petition. Contact your representatives. Plan your vote. You stay in control; nothing is sent without your say.</p>
            <Link to="/run-for-office" className="mt-7 inline-flex min-h-12 items-center gap-3 rounded-xl bg-[#F2B84B] px-5 text-sm font-black text-[#070B14] transition hover:-translate-y-0.5 hover:bg-[#FFD37B] focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-[#F2B84B]/25">
              <Flag className="h-5 w-5" aria-hidden="true" /> Run for Office
            </Link>
          </div>

          <figure className="w-full lg:col-span-5 lg:justify-self-end">
            <div className="overflow-hidden rounded-2xl border border-[#2A3A52] bg-[#0D1626] p-2 shadow-[0_24px_70px_rgba(0,0,0,0.35)]">
              <div className="aspect-[16/10] overflow-hidden rounded-xl bg-[#0D1626]">
                <img
                  src="/images/act-politician-cartoon.png"
                  alt="Cartoon of a pompous politician speaking at a Capitol podium"
                  className="h-full w-full object-cover object-center"
                  fetchPriority="high"
                />
              </div>
            </div>
            <figcaption className="pt-3 text-[10px] font-bold uppercase tracking-[0.18em] text-[#78869B]">Political cartoon &middot; Civic action</figcaption>
          </figure>
        </div>
      </header>

      <section id="act-option-petitions" aria-labelledby="petitions-heading" className="mt-9 overflow-hidden rounded-2xl border border-[#745A22] bg-[var(--color-surface)] p-5 shadow-[0_24px_70px_rgba(0,0,0,0.25)] sm:p-7">
        <div className="flex items-start gap-4">
          <span className="grid h-11 w-11 shrink-0 place-content-center rounded-xl bg-[#F2B84B] text-[#070B14]"><Signature className="h-5 w-5" aria-hidden="true" /></span>
          <div className="min-w-0">
            <p className="text-xs font-black uppercase tracking-[0.18em] text-[#F2B84B]">Community organizing</p>
            <h2 id="petitions-heading" className="mt-1 text-2xl font-extrabold sm:text-3xl">Find or start a petition</h2>
            <ul className="mt-3 grid gap-2 text-sm leading-6 text-[#BCC7D8] sm:text-base">
              <li className="flex gap-2"><span className="font-black text-[#F2B84B]" aria-hidden="true">•</span><span>Search for petitions about your issue.</span></li>
              <li className="flex gap-2"><span className="font-black text-[#F2B84B]" aria-hidden="true">•</span><span>Support one that already matches your goal.</span></li>
              <li className="flex gap-2"><span className="font-black text-[#F2B84B]" aria-hidden="true">•</span><span>Start a new petition only when none fit.</span></li>
            </ul>
          </div>
        </div>

        <div className="mt-6 rounded-xl border border-[#3A465A] bg-[#0D1626] p-4 sm:p-5">
          <div className="flex items-center gap-3">
            <span className="grid h-8 w-8 shrink-0 place-items-center rounded-full bg-[#F2B84B] text-sm font-black text-[#070B14]">1</span>
            <div><p className="text-xs font-black uppercase tracking-[0.16em] text-[#F2B84B]">Search first</p><h3 className="font-extrabold text-white">Find an existing petition</h3></div>
          </div>
          <form onSubmit={searchPetitions} className="mt-4 flex flex-col gap-2 sm:flex-row" role="search">
            <label className="sr-only" htmlFor="act-petition-search">Search petitions</label>
            <input id="act-petition-search" value={petitionQuery} onChange={(event) => setPetitionQuery(event.target.value)} minLength={2} maxLength={100} className="min-h-12 min-w-0 flex-1 rounded-xl border border-[#526078] bg-[#070B14] px-4 text-white placeholder:text-[#738299]" placeholder="Issue, target, or petition title" />
            <button type="submit" className="inline-flex min-h-12 items-center justify-center gap-2 rounded-xl bg-[#F2B84B] px-5 font-black text-[#070B14] hover:bg-[#FFD37B]"><Search className="h-4 w-4" />Search petitions</button>
          </form>
        </div>

        {petitionError && <p role="alert" className="mt-5 rounded-xl border border-red-400/30 bg-red-400/10 p-4 text-red-200">{petitionError}</p>}
        {petitionSearched && petitionLoading && <p className="mt-6 text-[#BCC7D8]">Loading petitions.</p>}
        {petitionSearched && !petitionLoading && !petitionError && petitions.length === 0 && <div className="mt-5 rounded-xl border border-[#6B5730] bg-[#151A22] p-5 sm:p-6">
          <div className="flex items-start gap-3"><span className="grid h-8 w-8 shrink-0 place-items-center rounded-full border border-[#F2B84B]/60 text-sm font-black text-[#F2B84B]">2</span><div><p className="text-xs font-black uppercase tracking-[0.16em] text-[#F2B84B]">No match found</p><h3 className="mt-1 text-xl font-bold">Start a focused petition</h3></div></div>
          <ul className="mt-4 grid gap-2 text-sm leading-6 text-[#A8B4C7]">
            <li className="flex gap-2"><span className="text-[#F2B84B]" aria-hidden="true">•</span><span>Name one clear action.</span></li>
            <li className="flex gap-2"><span className="text-[#F2B84B]" aria-hidden="true">•</span><span>Choose who can make the change.</span></li>
            <li className="flex gap-2"><span className="text-[#F2B84B]" aria-hidden="true">•</span><span>Invite others to support it.</span></li>
          </ul>
          <Link to={newPetitionPath(petitionContext.topicSlug, petitionContext.query)} className="mt-5 inline-flex min-h-12 w-full items-center justify-center rounded-xl bg-[#F2B84B] px-5 text-center font-black text-[#070B14] hover:bg-[#FFD37B] sm:w-auto">Start a {petitionContext.query || petitionQuery.trim()} petition</Link>
        </div>}
        {petitionSearched && !petitionLoading && petitions.length > 0 && <>
          <div className="mt-6 flex items-center gap-3"><span className="grid h-8 w-8 shrink-0 place-items-center rounded-full border border-emerald-400/50 text-sm font-black text-emerald-300">2</span><div><p className="text-xs font-black uppercase tracking-[0.16em] text-emerald-300">Matches found</p><h3 className="font-extrabold text-white">Review before starting another</h3></div></div>
          <div className="mt-4 grid gap-5 lg:grid-cols-2" aria-label="Matching community petitions">{petitions.map((petition) => <PetitionCard key={petition.id} petition={petition} />)}</div>
          <Link to={petitionSearchPath(petitionContext.topicSlug, petitionContext.query || petitionQuery)} className="mt-5 inline-flex text-sm font-black text-[#F2B84B] hover:underline">View all petition results</Link>
          <div className="mt-5 border-t border-[#3A465A] pt-5"><p className="text-sm font-bold text-[#BCC7D8]">None of these match your goal?</p><Link to={newPetitionPath(petitionContext.topicSlug, petitionContext.query)} className="mt-3 inline-flex min-h-11 items-center justify-center rounded-xl border border-[#F2B84B]/60 px-5 font-black text-[#F2B84B] hover:bg-[#F2B84B]/10">Start a different petition</Link></div>
        </>}
      </section>

      <div aria-label="ACT options" className="mt-9 sm:mt-12">
        <nav aria-label="Your two-step action path" className="grid grid-cols-2 gap-2 rounded-2xl border border-[#2A3A52] bg-[#0D1626] p-2">
          <a href="#act-option-reps" aria-label="Representation: Find my officials" className="flex min-h-16 items-center gap-3 rounded-xl border border-[#6B5730] bg-[#171A1D] px-4 py-3 text-left no-underline transition hover:border-[#F2B84B]/70 hover:bg-[#1D2024] focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-[#F2B84B]/25">
            <span className="grid h-9 w-9 shrink-0 place-items-center rounded-full bg-[#F2B84B] text-sm font-black text-[#070B14]">1</span>
            <span className="min-w-0 font-extrabold leading-tight text-white">Find officials</span>
            <Users className="ml-auto hidden h-5 w-5 shrink-0 text-[#F2B84B] sm:block" aria-hidden="true" />
          </a>
          <a href="#act-option-vote" aria-label="Elections: Plan my vote" className="flex min-h-16 items-center gap-3 rounded-xl px-4 py-3 text-left no-underline transition hover:bg-[#17243A] focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-[#F2B84B]/25">
            <span className="grid h-9 w-9 shrink-0 place-items-center rounded-full border border-[#4B5C74] bg-[#1E2E47] text-sm font-black text-[#D8E1ED]">2</span>
            <span className="min-w-0 font-extrabold leading-tight text-white">Plan my vote</span>
            <Vote className="ml-auto hidden h-5 w-5 shrink-0 text-[#8FA0B8] sm:block" aria-hidden="true" />
          </a>
        </nav>

        <section id="act-option-reps" aria-labelledby="act-option-reps-heading" className="mt-4 overflow-hidden rounded-2xl border border-[#2A3A52] bg-[#0D1626] shadow-[0_24px_70px_rgba(0,0,0,0.25)] sm:mt-5">
          <h2 id="act-option-reps-heading" className="sr-only">Find my representatives</h2>
          <iframe ref={representativesFrame} title="Step 1: Contact my representatives" src="/politics/find-rep?embed=1&local=1" onLoad={() => { if (sharedZip) representativesFrame.current?.contentWindow?.postMessage({ type: 'wtp:act-zip', zip: sharedZip }, window.location.origin); }} style={{ height: frameHeights.representatives }} className="block w-full border-0 bg-[#0b111b]" loading="eager" />
        </section>

        <div className="relative flex items-center justify-center py-4 sm:py-5" aria-label="Continue to step 2">
          <span aria-hidden="true" className="absolute inset-y-0 left-1/2 w-px -translate-x-1/2 bg-[#2A3A52]" />
          <a
            href="#act-option-vote"
            className="group relative inline-flex min-h-11 items-center gap-3 rounded-full border border-[#3A4B64] bg-[#101827] px-4 text-sm font-extrabold text-[#D8E1ED] transition hover:border-[#F2B84B]/70 hover:text-white focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-[#F2B84B]/25"
          >
            <span>Next: plan my vote</span>
            <ArrowDown className="h-4 w-4 text-[#F2B84B] transition-transform group-hover:translate-y-0.5" aria-hidden="true" />
          </a>
        </div>

        <section id="act-option-vote" aria-labelledby="act-option-vote-heading" className="scroll-mt-28 overflow-hidden rounded-2xl border border-[#2A3A52] bg-[#0D1626] shadow-[0_24px_70px_rgba(0,0,0,0.25)]">
          <h2 id="act-option-vote-heading" className="sr-only">Plan my vote</h2>
          <iframe ref={electionsFrame} title="Step 2: See my next election" src="/elections?embed=1" style={{ height: frameHeights.elections }} className="block w-full border-0 bg-[#eef1f5]" loading="lazy" />
        </section>
      </div>
    </div>
  </main>;
}


