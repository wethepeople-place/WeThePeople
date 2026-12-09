import {
  ArrowLeft,
  ArrowRight,
  BadgeCheck,
  Building2,
  CalendarClock,
  CheckCircle2,
  ExternalLink,
  FileCheck2,
  Flag,
  Landmark,
  MapPin,
  ShieldCheck,
  Users,
} from 'lucide-react';
import { FormEvent, useEffect, useMemo, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { useProfileZip } from '../hooks/useProfileZip';

type OfficeLevel = 'all' | 'local' | 'state' | 'federal';
type Commitment = 'community' | 'full' | 'either';

type Office = {
  id: string;
  title: string;
  level: Exclude<OfficeLevel, 'all'>;
  fit: Exclude<Commitment, 'either'>[];
  summary: string;
  qualifications: string;
  filingAuthority: string;
  committee: string;
  disclosure: string;
  referenceFee: string;
  source: string;
};

const MARYLAND_COUNTIES = [
  'Allegany County', 'Anne Arundel County', 'Baltimore City', 'Baltimore County',
  'Calvert County', 'Caroline County', 'Carroll County', 'Cecil County',
  'Charles County', 'Dorchester County', 'Frederick County', 'Garrett County',
  'Harford County', 'Howard County', 'Kent County', 'Montgomery County',
  "Prince George's County", "Queen Anne's County", "St. Mary's County",
  'Somerset County', 'Talbot County', 'Washington County', 'Wicomico County',
  'Worcester County',
] as const;

const OFFICES: Office[] = [
  {
    id: 'board-of-education',
    title: 'Board of Education',
    level: 'local',
    fit: ['community'],
    summary: 'Help shape school policy, budgets, leadership, and priorities in your county.',
    qualifications: 'County residency and any district-specific requirements must be confirmed with the local board of elections.',
    filingAuthority: 'County board of elections',
    committee: 'Authorized candidate campaign committee required for Maryland state and local candidates.',
    disclosure: 'Local financial disclosure requirements apply.',
    referenceFee: '$25 in the published 2026 Maryland requirements',
    source: 'https://elections.maryland.gov/candidacy/requirements.html',
  },
  {
    id: 'county-legislative',
    title: 'County Council or Commissioner',
    level: 'local',
    fit: ['community', 'full'],
    summary: 'Make decisions about county services, zoning, public safety, taxes, and spending.',
    qualifications: 'Residency, district, age, and voter-registration requirements vary by county and office.',
    filingAuthority: 'County board of elections',
    committee: 'Authorized candidate campaign committee required for Maryland state and local candidates.',
    disclosure: 'County financial disclosure is required.',
    referenceFee: '$25 in the published 2026 Maryland requirements',
    source: 'https://elections.maryland.gov/candidacy/requirements.html',
  },
  {
    id: 'municipal-office',
    title: 'Mayor or Municipal Council',
    level: 'local',
    fit: ['community', 'full'],
    summary: 'Lead or legislate for a city or town, often on the issues closest to daily life.',
    qualifications: 'Municipal rules, election dates, filing location, and fees vary. Confirm them directly with the municipality.',
    filingAuthority: 'Municipal clerk or local election authority',
    committee: 'Campaign-finance registration depends on the office and local election structure.',
    disclosure: 'Municipal or local disclosure rules may apply.',
    referenceFee: 'Varies by municipality',
    source: 'https://elections.maryland.gov/elections/municipal_elections.html',
  },
  {
    id: 'county-executive',
    title: 'County Executive',
    level: 'local',
    fit: ['full'],
    summary: 'Run the executive branch of a charter county and propose budgets and policy priorities.',
    qualifications: 'Only some Maryland counties elect a county executive. Local charter and residency rules apply.',
    filingAuthority: 'County board of elections',
    committee: 'Authorized candidate campaign committee required.',
    disclosure: 'County financial disclosure is required.',
    referenceFee: '$25 in the published 2026 Maryland requirements',
    source: 'https://elections.maryland.gov/candidacy/requirements.html',
  },
  {
    id: 'house-of-delegates',
    title: 'Maryland House of Delegates',
    level: 'state',
    fit: ['community', 'full'],
    summary: 'Write and vote on Maryland laws, the state budget, and statewide policy.',
    qualifications: 'State constitutional age, citizenship, residency, and legislative-district requirements apply.',
    filingAuthority: 'Maryland State Board of Elections',
    committee: 'Authorized candidate campaign committee required.',
    disclosure: 'State financial disclosure is required.',
    referenceFee: '$50 in the published 2026 Maryland requirements',
    source: 'https://elections.maryland.gov/candidacy/requirements.html',
  },
  {
    id: 'state-senate',
    title: 'Maryland State Senate',
    level: 'state',
    fit: ['full'],
    summary: 'Represent a legislative district and vote on laws, budgets, and appointments.',
    qualifications: 'State constitutional age, citizenship, residency, and legislative-district requirements apply.',
    filingAuthority: 'Maryland State Board of Elections',
    committee: 'Authorized candidate campaign committee required.',
    disclosure: 'State financial disclosure is required.',
    referenceFee: '$50 in the published 2026 Maryland requirements',
    source: 'https://elections.maryland.gov/candidacy/requirements.html',
  },
  {
    id: 'statewide-office',
    title: 'Maryland Statewide Office',
    level: 'state',
    fit: ['full'],
    summary: 'Consider Governor, Comptroller, or Attorney General when your campaign is statewide.',
    qualifications: 'Each statewide office has separate constitutional and professional qualifications.',
    filingAuthority: 'Maryland State Board of Elections',
    committee: 'Authorized candidate campaign committee required.',
    disclosure: 'State financial disclosure is required.',
    referenceFee: '$290 in the published 2026 Maryland requirements',
    source: 'https://elections.maryland.gov/candidacy/requirements.html',
  },
  {
    id: 'us-house',
    title: 'U.S. House of Representatives',
    level: 'federal',
    fit: ['full'],
    summary: 'Represent a Maryland congressional district in the United States House.',
    qualifications: 'Federal constitutional qualifications and Maryland ballot-access rules both apply.',
    filingAuthority: 'Maryland State Board of Elections for ballot access; FEC for campaign finance',
    committee: 'Federal candidates generally trigger FEC registration and reporting after raising or spending more than $5,000.',
    disclosure: 'Federal candidate and committee reporting requirements apply.',
    referenceFee: '$100 Maryland filing fee in the published 2026 requirements',
    source: 'https://www.fec.gov/help-candidates-and-committees/registering-candidate/',
  },
  {
    id: 'us-senate',
    title: 'U.S. Senate',
    level: 'federal',
    fit: ['full'],
    summary: 'Represent Maryland statewide in the United States Senate.',
    qualifications: 'Federal constitutional qualifications and Maryland ballot-access rules both apply.',
    filingAuthority: 'Maryland State Board of Elections for ballot access; FEC for campaign finance',
    committee: 'Federal candidates generally trigger FEC registration and reporting after raising or spending more than $5,000.',
    disclosure: 'Federal candidate and committee reporting requirements apply.',
    referenceFee: '$290 Maryland filing fee in the published 2026 requirements',
    source: 'https://www.fec.gov/help-candidates-and-committees/registering-candidate/',
  },
];

const levelLabel: Record<Office['level'], string> = {
  local: 'Local office',
  state: 'State office',
  federal: 'Federal office',
};

function isMarylandZip(zip: string) {
  if (!/^\d{5}$/.test(zip)) return false;
  const value = Number(zip);
  return value >= 20600 && value <= 21999;
}

export default function RunForOfficePage() {
  const profileZip = useProfileZip();
  const [zip, setZip] = useState('');
  const [county, setCounty] = useState('');
  const [level, setLevel] = useState<OfficeLevel>('all');
  const [commitment, setCommitment] = useState<Commitment>('either');
  const [submitted, setSubmitted] = useState(false);
  const [error, setError] = useState('');
  const [selectedOffice, setSelectedOffice] = useState<Office | null>(null);
  const planRef = useRef<HTMLElement | null>(null);

  useEffect(() => {
    if (isMarylandZip(profileZip)) setZip((current) => current || profileZip);
  }, [profileZip]);

  const matches = useMemo(() => OFFICES.filter((office) => {
    const levelMatch = level === 'all' || office.level === level;
    const commitmentMatch = commitment === 'either' || office.fit.includes(commitment);
    return levelMatch && commitmentMatch;
  }), [commitment, level]);

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (!isMarylandZip(zip)) {
      setError('Enter a five-digit Maryland ZIP code.');
      setSubmitted(false);
      return;
    }
    if (!county) {
      setError('Choose your Maryland county or Baltimore City.');
      setSubmitted(false);
      return;
    }
    setError('');
    setSelectedOffice(null);
    setSubmitted(true);
  };

  const chooseOffice = (office: Office) => {
    setSelectedOffice(office);
    window.setTimeout(() => planRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' }), 0);
  };

  const filingAuthority = selectedOffice?.level === 'local'
    ? `${selectedOffice.filingAuthority} for ${county}`
    : selectedOffice?.filingAuthority;

  const checklist = selectedOffice ? [
    `Confirm the exact ${selectedOffice.title} district for ZIP ${zip} with the election authority.`,
    `Verify every qualification for ${selectedOffice.title} before announcing or spending campaign money.`,
    `Contact ${filingAuthority} and request the next-cycle candidate packet and filing calendar.`,
    selectedOffice.committee,
    selectedOffice.disclosure,
    `Confirm the current filing fee or petition requirement. The ${selectedOffice.referenceFee.toLowerCase()} is a reference, not a promise of the next-cycle amount.`,
    'File every required original, notarized form, fee, and petition before the official deadline.',
    'Turn your ranked WeThePeople agenda into a short public platform and a set of measurable promises.',
  ] : [];

  return <main className="min-h-screen bg-[#070B14] px-4 pb-32 pt-8 text-[#F8FAFC] sm:px-8 sm:pt-12">
    <div className="mx-auto max-w-[1120px]">
      <Link to="/act" className="inline-flex items-center gap-2 text-sm font-bold text-[#A8B4C7] transition hover:text-white">
        <ArrowLeft className="h-4 w-4" aria-hidden="true" /> Back to ACT
      </Link>

      <header className="relative mt-6 overflow-hidden rounded-3xl border border-[#2A3A52] bg-[#0D1626] p-6 sm:p-10 lg:p-14">
        <div aria-hidden="true" className="pointer-events-none absolute inset-0 bg-[radial-gradient(circle_at_85%_10%,rgba(242,184,75,.16),transparent_35%),radial-gradient(circle_at_10%_100%,rgba(23,59,112,.5),transparent_42%)]" />
        <div className="relative max-w-3xl">
          <span className="inline-flex items-center gap-2 rounded-full border border-[#F2B84B]/40 bg-[#F2B84B]/10 px-3 py-1.5 text-xs font-black uppercase tracking-[.16em] text-[#F2B84B]">
            <Flag className="h-4 w-4" aria-hidden="true" /> Maryland pilot
          </span>
          <h1 className="mt-6 text-4xl font-black tracking-[-.04em] sm:text-6xl">Thinking about running for office?</h1>
          <p className="mt-5 max-w-2xl text-lg leading-8 text-[#C5D0E0] sm:text-xl">Find an office that fits, understand the official requirements, and leave with a practical first-step plan.</p>
          <div className="mt-7 flex flex-wrap gap-3 text-sm font-bold text-[#D8E1ED]">
            <span className="rounded-full bg-white/[.06] px-4 py-2">Official sources</span>
            <span className="rounded-full bg-white/[.06] px-4 py-2">Maryland offices</span>
            <span className="rounded-full bg-white/[.06] px-4 py-2">Personal checklist</span>
          </div>
        </div>
      </header>

      <section className="mt-8 rounded-2xl border border-amber-300/30 bg-amber-300/[.07] p-5 sm:p-6" aria-label="Election cycle notice">
        <div className="flex gap-4">
          <CalendarClock className="mt-0.5 h-6 w-6 shrink-0 text-[#F2B84B]" aria-hidden="true" />
          <div>
            <h2 className="font-extrabold text-[#F8FAFC]">Next-cycle deadlines require official confirmation</h2>
            <p className="mt-1 text-sm leading-6 text-[#C5D0E0]">Maryland&rsquo;s published 2026 filing deadlines have passed. This guide uses the official 2026 requirements as a reference and directs you to the correct authority for the next filing window. Last reviewed December 6, 2026.</p>
          </div>
        </div>
      </section>

      <section className="mt-8 overflow-hidden rounded-3xl border border-[#2A3A52] bg-[#0D1626]" aria-labelledby="office-matcher-heading">
        <div className="border-b border-[#2A3A52] bg-[#121F33] p-6 sm:p-8">
          <p className="text-xs font-black uppercase tracking-[.18em] text-[#F2B84B]">Step 1</p>
          <h2 id="office-matcher-heading" className="mt-2 text-3xl font-black tracking-tight">Find offices that fit you</h2>
          <p className="mt-2 text-[#A8B4C7]">This is guidance, not a declaration of candidacy. Nothing is filed or sent.</p>
        </div>

        <form onSubmit={submit} className="space-y-8 p-6 sm:p-8">
          <div className="grid gap-5 md:grid-cols-2">
            <label className="block text-sm font-extrabold" htmlFor="candidate-zip">
              Maryland ZIP code
              <span className="mt-2 flex items-center gap-3 rounded-xl border border-[#3A4B64] bg-[#080E19] px-4 focus-within:border-[#F2B84B]">
                <MapPin className="h-5 w-5 text-[#F2B84B]" aria-hidden="true" />
                <input id="candidate-zip" inputMode="numeric" maxLength={5} value={zip} onChange={(event) => setZip(event.target.value.replace(/\D/g, '').slice(0, 5))} placeholder="21136" className="min-h-14 w-full bg-transparent text-base font-semibold outline-none placeholder:text-[#60708A]" />
              </span>
            </label>

            <label className="block text-sm font-extrabold" htmlFor="candidate-county">
              County or Baltimore City
              <select id="candidate-county" value={county} onChange={(event) => setCounty(event.target.value)} className="mt-2 min-h-14 w-full rounded-xl border border-[#3A4B64] bg-[#080E19] px-4 text-base font-semibold outline-none focus:border-[#F2B84B]">
                <option value="">Choose location</option>
                {MARYLAND_COUNTIES.map((name) => <option key={name} value={name}>{name}</option>)}
              </select>
            </label>
          </div>

          <fieldset>
            <legend className="text-sm font-extrabold">What level interests you?</legend>
            <div className="mt-3 grid gap-3 sm:grid-cols-4">
              {([
                ['all', 'Not sure yet'],
                ['local', 'Local'],
                ['state', 'State'],
                ['federal', 'Federal'],
              ] as const).map(([value, label]) => <label key={value} className={`cursor-pointer rounded-xl border p-4 text-center text-sm font-extrabold transition ${level === value ? 'border-[#F2B84B] bg-[#F2B84B]/10 text-[#F2B84B]' : 'border-[#3A4B64] bg-[#080E19] text-[#C5D0E0] hover:border-[#60708A]'}`}>
                <input type="radio" name="office-level" value={value} checked={level === value} onChange={() => setLevel(value)} className="sr-only" />
                {label}
              </label>)}
            </div>
          </fieldset>

          <fieldset>
            <legend className="text-sm font-extrabold">What commitment feels realistic?</legend>
            <div className="mt-3 grid gap-3 sm:grid-cols-3">
              {([
                ['community', 'Part-time / community'],
                ['full', 'Full-time public service'],
                ['either', 'Show me both'],
              ] as const).map(([value, label]) => <label key={value} className={`cursor-pointer rounded-xl border p-4 text-center text-sm font-extrabold transition ${commitment === value ? 'border-[#63B3FF] bg-[#0A84FF]/10 text-[#63B3FF]' : 'border-[#3A4B64] bg-[#080E19] text-[#C5D0E0] hover:border-[#60708A]'}`}>
                <input type="radio" name="commitment" value={value} checked={commitment === value} onChange={() => setCommitment(value)} className="sr-only" />
                {label}
              </label>)}
            </div>
          </fieldset>

          {error && <p role="alert" className="rounded-xl border border-red-400/30 bg-red-400/10 px-4 py-3 text-sm font-bold text-red-200">{error}</p>}

          <button type="submit" className="inline-flex min-h-14 w-full items-center justify-center gap-3 rounded-xl bg-[#F2B84B] px-6 text-base font-black text-[#070B14] transition hover:bg-[#FFD37B] sm:w-auto">
            Show offices I can run for <ArrowRight className="h-5 w-5" aria-hidden="true" />
          </button>
        </form>
      </section>

      {submitted && <section className="mt-10" aria-labelledby="recommended-offices-heading">
        <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-end">
          <div>
            <p className="text-xs font-black uppercase tracking-[.18em] text-[#F2B84B]">Step 2</p>
            <h2 id="recommended-offices-heading" className="mt-2 text-3xl font-black tracking-tight">Recommended Maryland offices</h2>
            <p className="mt-2 text-[#A8B4C7]">Based on {zip}, {county}, your preferred level, and commitment.</p>
          </div>
          <span className="text-sm font-bold text-[#8FA0B8]">{matches.length} matches</span>
        </div>

        {matches.length === 0 ? <div className="mt-6 rounded-2xl border border-[#2A3A52] bg-[#0D1626] p-8 text-center">
          <p className="font-extrabold">No offices match those exact choices.</p>
          <p className="mt-2 text-sm text-[#A8B4C7]">Choose "Show me both" or "Not sure yet" to widen the results.</p>
        </div> : <div className="mt-6 grid gap-5 lg:grid-cols-2">
          {matches.map((office) => <article key={office.id} className="flex flex-col rounded-2xl border border-[#2A3A52] bg-[#0D1626] p-6 shadow-[0_20px_50px_rgba(0,0,0,.18)]">
            <div className="flex items-start justify-between gap-4">
              <div>
                <span className="text-xs font-black uppercase tracking-[.16em] text-[#63B3FF]">{levelLabel[office.level]}</span>
                <h3 className="mt-2 text-2xl font-black tracking-tight">{office.title}</h3>
              </div>
              {office.level === 'local' ? <Building2 className="h-7 w-7 shrink-0 text-[#F2B84B]" aria-hidden="true" /> : <Landmark className="h-7 w-7 shrink-0 text-[#F2B84B]" aria-hidden="true" />}
            </div>
            <p className="mt-4 leading-7 text-[#C5D0E0]">{office.summary}</p>
            <dl className="mt-5 space-y-3 border-t border-[#2A3A52] pt-5 text-sm">
              <div><dt className="font-extrabold text-white">Qualifications</dt><dd className="mt-1 leading-6 text-[#A8B4C7]">{office.qualifications}</dd></div>
              <div><dt className="font-extrabold text-white">Filing authority</dt><dd className="mt-1 leading-6 text-[#A8B4C7]">{office.level === 'local' ? `${office.filingAuthority} for ${county}` : office.filingAuthority}</dd></div>
              <div><dt className="font-extrabold text-white">Reference fee</dt><dd className="mt-1 leading-6 text-[#A8B4C7]">{office.referenceFee}</dd></div>
            </dl>
            <div className="mt-auto flex flex-col gap-3 pt-6 sm:flex-row">
              <button type="button" onClick={() => chooseOffice(office)} className="inline-flex min-h-12 flex-1 items-center justify-center gap-2 rounded-xl bg-[#173B70] px-4 text-sm font-black text-white transition hover:bg-[#1F4C8E]">
                Build my plan <ArrowRight className="h-4 w-4" aria-hidden="true" />
                <span className="sr-only"> for {office.title}</span>
              </button>
              <a href={office.source} target="_blank" rel="noreferrer" className="inline-flex min-h-12 items-center justify-center gap-2 rounded-xl border border-[#3A4B64] px-4 text-sm font-extrabold text-[#C5D0E0] transition hover:border-[#F2B84B]/60 hover:text-white">
                Official source <ExternalLink className="h-4 w-4" aria-hidden="true" />
              </a>
            </div>
          </article>)}
        </div>}
      </section>}

      {selectedOffice && <section ref={planRef} className="mt-12 scroll-mt-24 overflow-hidden rounded-3xl border border-[#315A91] bg-[#0D1626]" aria-labelledby="personal-plan-heading">
        <div className="bg-[#173B70] p-6 sm:p-8">
          <div className="flex items-start gap-4">
            <span className="grid h-12 w-12 shrink-0 place-items-center rounded-full bg-[#F2B84B] text-[#070B14]"><FileCheck2 className="h-6 w-6" aria-hidden="true" /></span>
            <div>
              <p className="text-xs font-black uppercase tracking-[.18em] text-[#B9CBE7]">Step 3 � Your starter plan</p>
              <h2 id="personal-plan-heading" className="mt-2 text-3xl font-black tracking-tight">Run for {selectedOffice.title}</h2>
              <p className="mt-2 text-[#D5E2F5]">A safe first sequence for {county}. Confirm each legal step with the linked election authority.</p>
            </div>
          </div>
        </div>
        <ol className="grid gap-0 p-6 sm:p-8">
          {checklist.map((item, index) => <li key={item} className="flex gap-4 border-b border-[#2A3A52] py-5 first:pt-0 last:border-0 last:pb-0">
            <span className="grid h-8 w-8 shrink-0 place-items-center rounded-full border border-[#4B5C74] bg-[#121F33] text-sm font-black text-[#F2B84B]">{index + 1}</span>
            <p className="pt-1 leading-7 text-[#D8E1ED]">{item}</p>
          </li>)}
        </ol>
        <div className="grid gap-4 border-t border-[#2A3A52] bg-[#080E19] p-6 sm:grid-cols-3 sm:p-8">
          <a href="https://elections.maryland.gov/candidacy/" target="_blank" rel="noreferrer" className="rounded-xl border border-[#3A4B64] p-4 transition hover:border-[#F2B84B]/60">
            <BadgeCheck className="h-5 w-5 text-[#F2B84B]" aria-hidden="true" /><p className="mt-3 font-extrabold">Maryland candidacy guide</p><p className="mt-1 text-sm leading-6 text-[#8FA0B8]">Forms, procedures, and notices</p>
          </a>
          <a href="https://elections.maryland.gov/about/county_boards.html" target="_blank" rel="noreferrer" className="rounded-xl border border-[#3A4B64] p-4 transition hover:border-[#F2B84B]/60">
            <Users className="h-5 w-5 text-[#F2B84B]" aria-hidden="true" /><p className="mt-3 font-extrabold">Local election boards</p><p className="mt-1 text-sm leading-6 text-[#8FA0B8]">Find the correct filing office</p>
          </a>
          <a href="https://campaignfinance.maryland.gov/" target="_blank" rel="noreferrer" className="rounded-xl border border-[#3A4B64] p-4 transition hover:border-[#F2B84B]/60">
            <ShieldCheck className="h-5 w-5 text-[#F2B84B]" aria-hidden="true" /><p className="mt-3 font-extrabold">Campaign finance</p><p className="mt-1 text-sm leading-6 text-[#8FA0B8]">Committee and reporting portal</p>
          </a>
        </div>
      </section>}

      <section className="mt-10 rounded-2xl border border-[#2A3A52] bg-[#0D1626] p-6 sm:p-8" aria-labelledby="guidance-boundary-heading">
        <div className="flex gap-4">
          <CheckCircle2 className="mt-1 h-6 w-6 shrink-0 text-[#63B3FF]" aria-hidden="true" />
          <div>
            <h2 id="guidance-boundary-heading" className="text-xl font-black">Guidance, not legal advice</h2>
            <p className="mt-2 leading-7 text-[#A8B4C7]">Election rules can change and local offices can follow different calendars. Always confirm qualifications, forms, signatures, fees, and deadlines with the Maryland State Board of Elections, the FEC, or the appropriate local authority before acting.</p>
          </div>
        </div>
      </section>
    </div>
  </main>;
}

