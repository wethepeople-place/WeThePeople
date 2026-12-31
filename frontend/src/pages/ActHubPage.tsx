import { ArrowDown, Flag, Users, Vote } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';

import CommunityPetitions from '../components/CommunityPetitions';

export default function ActHubPage() {
  const electionsFrame = useRef<HTMLIFrameElement | null>(null);
  const representativesFrame = useRef<HTMLIFrameElement | null>(null);
  const [sharedZip, setSharedZip] = useState('');
  const [frameHeights, setFrameHeights] = useState({ elections: 560, representatives: 520 });
  const location = useLocation();

  useEffect(() => {
    const targetId = location.hash.slice(1);
    if (!targetId) return;
    document.getElementById(targetId)?.scrollIntoView({ block: 'start' });
  }, [location.hash]);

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

      <div className="mt-9">
        <CommunityPetitions />
      </div>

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


