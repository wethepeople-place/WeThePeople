import React, { useState, useEffect, useMemo, useRef } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { MapPin, Search, Users, AlertCircle, ArrowLeft, ArrowRight, Heart, ExternalLink, FileText, Vote as VoteIcon, ChartNoAxesCombined, Landmark, Building2, Mail, Phone, School } from 'lucide-react';
import { motion } from 'framer-motion';
import { getApiBaseUrl } from '../api/client';
import { fetchPromises, type PromiseItem } from '../api/civic';
import { PoliticsSectorHeader } from '../components/SectorHeader';
import RepresentativeActPanel from '../components/RepresentativeActPanel';
import useEmbeddedFrameHeight from '../hooks/useEmbeddedFrameHeight';
import { useProfileZip } from '../hooks/useProfileZip';
import {
  billContextLabel,
  normalizeZip,
  parseBillActionContext,
  prioritizeRepresentativesForBill,
  type BillActionContext,
} from '../lib/billActionContext';

// ?? Types ??

interface Representative {
  person_id: string;
  display_name: string;
  party: string;
  chamber: string;
  state: string;
  district: string | null;
  photo_url: string | null;
  bioguide_id: string | null;
  is_active: boolean;
  profile_available?: boolean;
  official_url?: string | null;
  votes: Array<{
    question: string | null;
    bill_title: string | null;
    vote_date: string | null;
    result: string | null;
    position: string;
    related_bill: string | null;
    source_url: string | null;
    source_name: string;
  }>;
  bills: Array<{
    bill_id: string;
    role: string;
    title: string;
    policy_area: string | null;
    status: string | null;
    latest_action: string | null;
    latest_action_date: string | null;
    source_url: string;
    source_name: string;
  }>;
  election_forecasts: Array<{
    id: number;
    question: string;
    candidate_option: { key: string; label: string; party?: string | null };
    closes_at: string | null;
    source_url: string;
    source_name: string;
    forecast_url: string;
  }>;
  promises: PromiseItem[];
  committees: Array<{ committee_name: string; role: string }>;
  trades: unknown[];
  donors: unknown[];
  anomalies: unknown[];
  sources: Array<{ name: string; url: string }>;
}

interface RepLookupResponse {
  zip: string;
  total: number;
  representatives: Representative[];
}

interface GovernmentOfficial {
  id: string;
  display_name: string;
  title: string;
  party?: string | null;
  group: 'statewide' | 'state_legislature' | 'county_city' | 'school' | 'judicial' | 'other';
  government_level: 'state' | 'local' | 'other';
  district?: {
    type?: string | null;
    label?: string | null;
    city?: string | null;
    state?: string | null;
  };
  contacts?: {
    phone?: string | null;
    email?: string | null;
    contact_url?: string | null;
    office_url?: string | null;
  };
  photo_url?: string | null;
  source?: { name?: string; url?: string; last_updated?: string | null };
}

interface GovernmentLookupResponse {
  officials: GovernmentOfficial[];
  groups: Partial<Record<GovernmentOfficial['group'], GovernmentOfficial[]>>;
  jurisdiction?: { state?: string; zip_code?: string };
  privacy?: { raw_address_stored?: boolean; raw_address_logged?: boolean };
  coverage?: { status?: string; notes?: string[] };
}

type LookupPayload = Record<string, any> & { representatives?: any[] };

const LOOKUP_CACHE_TTL_MS = 24 * 60 * 60 * 1000;
const LOOKUP_CACHE_PREFIX = 'wtp:representative-lookup:v3:';
const LOOKUP_TIMEOUT_MS = 20_000;
const LOOKUP_RETRY_DELAYS_MS = [0, 350, 900];

function waitForLookupRetry(delayMs: number, signal: AbortSignal) {
  if (!delayMs) return Promise.resolve();
  return new Promise<void>((resolve, reject) => {
    const timeoutId = window.setTimeout(() => {
      signal.removeEventListener('abort', onAbort);
      resolve();
    }, delayMs);
    const onAbort = () => {
      window.clearTimeout(timeoutId);
      reject(new DOMException('Lookup aborted', 'AbortError'));
    };
    signal.addEventListener('abort', onAbort, { once: true });
  });
}

export async function fetchLookupWithRetry(url: string, signal: AbortSignal) {
  let lastError: unknown;
  for (let attempt = 0; attempt < LOOKUP_RETRY_DELAYS_MS.length; attempt += 1) {
    await waitForLookupRetry(LOOKUP_RETRY_DELAYS_MS[attempt], signal);
    try {
      const response = await fetch(url, { cache: 'no-store', signal });
      const retryableStatus = response.status === 502 || response.status === 503 || response.status === 504;
      if (!retryableStatus || attempt === LOOKUP_RETRY_DELAYS_MS.length - 1) return response;
      lastError = new Error(`HTTP ${response.status}`);
    } catch (error) {
      if (signal.aborted || attempt === LOOKUP_RETRY_DELAYS_MS.length - 1) throw error;
      lastError = error;
    }
  }
  throw lastError instanceof Error ? lastError : new Error('Representative lookup failed');
}

function isHouseRepresentative(rep: any): boolean {
  const chamber = String(rep?.chamber || '').toLowerCase();
  return chamber.includes('house') || chamber === 'lower';
}

function isSenator(rep: any): boolean {
  const chamber = String(rep?.chamber || '').toLowerCase();
  return chamber.includes('senate') || chamber === 'upper';
}

/**
 * A ZIP can cross House districts, but its two senators are unambiguous.
 * Never present a broad or ambiguous House delegation as though every member
 * represents the visitor. Older API responses did exactly that, so this also
 * protects the UI if one is returned by a stale backend process.
 */
function keepOnlyZipSpecificRepresentatives(data: LookupPayload): LookupPayload {
  const representatives = Array.isArray(data?.representatives) ? data.representatives : [];
  const houseCount = representatives.filter(isHouseRepresentative).length;
  const districtResolutionRequired =
    data?.district_resolution_required === true
    || data?.district_ambiguous === true
    || houseCount !== 1
    || representatives.length > 3;

  if (!districtResolutionRequired) return data;

  return {
    ...data,
    district_resolution_required: true,
    representatives: representatives.filter(isSenator),
  };
}

function privateLookupCacheStores(): Storage[] {
  const stores: Storage[] = [];
  try {
    stores.push(window.localStorage);
  } catch {
    // Persistent storage can be disabled by the visitor's browser.
  }
  try {
    stores.push(window.sessionStorage);
  } catch {
    // Session storage is only a fallback; lookups still work without it.
  }
  return stores;
}

function readCachedLookup(zipCode: string): LookupPayload | null {
  const key = `${LOOKUP_CACHE_PREFIX}${zipCode}`;
  const now = Date.now();
  for (const storage of privateLookupCacheStores()) {
    try {
      const raw = storage.getItem(key);
      if (!raw) continue;
      const parsed = JSON.parse(raw) as { expiresAt?: number; data?: LookupPayload };
      if (!parsed.expiresAt || parsed.expiresAt <= now || !parsed.data) {
        storage.removeItem(key);
        continue;
      }
      return parsed.data;
    } catch {
      // Try the next private browser store before falling back to the API.
    }
  }
  return null;
}

function writeCachedLookup(zipCode: string, data: LookupPayload) {
  const key = `${LOOKUP_CACHE_PREFIX}${zipCode}`;
  const entry = JSON.stringify({ expiresAt: Date.now() + LOOKUP_CACHE_TTL_MS, data });
  for (const storage of privateLookupCacheStores()) {
    try {
      storage.setItem(key, entry);
    } catch {
      // A failed private cache write must never block the lookup result.
    }
  }
}

// ?? Party tokens ??
// Hex pair enables opacity combinations like `${hex}20`/`${hex}33`/`${hex}10`
const PARTY_HEX: Record<string, string> = {
  D: '#4A7FDE',
  R: '#E05555',
  I: '#B06FD8',
};
const PARTY_TOKEN: Record<string, string> = {
  D: 'var(--color-dem)',
  R: 'var(--color-rep)',
  I: 'var(--color-ind)',
};

function partyHex(party: string): string {
  return PARTY_HEX[party?.charAt(0)] || '#7F8590';
}

function partyToken(party: string): string {
  return PARTY_TOKEN[party?.charAt(0)] || 'var(--color-text-2)';
}

function partyLabel(party: string): string {
  const map: Record<string, string> = { D: 'Democrat', R: 'Republican', I: 'Independent' };
  return map[party?.charAt(0)] || party;
}

function chamberLabel(chamber: string): string {
  if (!chamber) return '';
  const c = chamber.toLowerCase();
  if (c.includes('senate') || c === 'upper') return 'Senate';
  return 'House';
}

function initials(name: string): string {
  return name
    .split(/\s+/)
    .filter(Boolean)
    .map((w) => w[0])
    .slice(0, 2)
    .join('')
    .toUpperCase();
}

function officialPortraitUrl(rep: Representative): string | null {
  if (rep.photo_url) return rep.photo_url;
  const bioguideId = (rep.bioguide_id || '').trim().toUpperCase();
  if (!/^[A-Z]\d{6}$/.test(bioguideId)) return null;
  return `https://unitedstates.github.io/images/congress/225x275/${bioguideId}.jpg`;
}

function RepresentativePortrait({ rep, size = 56, radius = '50%' }: { rep: Representative; size?: number; radius?: number | string }) {
  const portraitUrl = officialPortraitUrl(rep);
  const sourceUrl = 'https://github.com/unitedstates/images#public-domain';
  const creditWidth = portraitUrl ? Math.max(size, 96) : size;

  return <div style={{ width: creditWidth, flexShrink: 0, textAlign: 'center' }}>
    <div style={{ position: 'relative', width: size, height: size, margin: '0 auto', borderRadius: radius, overflow: 'hidden', display: 'grid', placeItems: 'center', background: `${partyHex(rep.party)}1F`, border: '2px solid var(--color-border-hover)', color: 'var(--color-text-1)', fontFamily: "'Inter', sans-serif", fontSize: Math.max(13, Math.round(size * .29)), fontWeight: 750 }}>
      {initials(rep.display_name)}
      {portraitUrl && <img
        src={portraitUrl}
        alt={`Official portrait of ${rep.display_name}`}
        loading="lazy"
        onError={(event) => { event.currentTarget.style.display = 'none'; }}
        style={{ position: 'absolute', inset: 0, width: '100%', height: '100%', objectFit: 'cover', objectPosition: 'center top' }}
      />}
    </div>
    {portraitUrl && <a href={sourceUrl} target="_blank" rel="noreferrer" style={{ display: 'inline-block', marginTop: 4, color: '#9eabbc', fontSize: 9, lineHeight: 1.2, textDecoration: 'none', whiteSpace: 'nowrap' }}>
      Public domain ? GPO
    </a>}
  </div>;
}


function normalizedBillReference(value: string | null | undefined): string {
  return (value || '').toLowerCase().replace(/[^a-z0-9]/g, '');
}

function voteForSelectedBill(rep: Representative, context: BillActionContext) {
  const billKeys = [context.billId.split('-')[0], context.billNumber]
    .map(normalizedBillReference)
    .filter(Boolean);
  const titleKey = normalizedBillReference(context.billTitle);

  return rep.votes.find((vote) => {
    const references = [vote.related_bill, vote.bill_title, vote.question]
      .map(normalizedBillReference)
      .filter(Boolean);
    return references.some((reference) => billKeys.some((key) => reference.includes(key) || key.includes(reference)))
      || Boolean(titleKey && references.some((reference) => reference.includes(titleKey) || titleKey.includes(reference)));
  }) || null;
}

function BillContactRepresentativeCard({
  rep,
  billContext,
  issueSlug,
  openLinksInNewTab = false,
}: {
  rep: Representative;
  billContext: BillActionContext;
  issueSlug?: string;
  openLinksInNewTab?: boolean;
}) {
  const vote = voteForSelectedBill(rep, billContext);
  const position = vote?.position?.trim() || '';
  const normalizedPosition = position.toLowerCase();
  const positionColor = /^(yea|yes|aye|for|support)/.test(normalizedPosition)
    ? '#72f0bd'
    : /^(nay|no|against|oppose)/.test(normalizedPosition)
      ? '#ff9ca8'
      : '#f4cf3f';
  const office = chamberLabel(rep.chamber) === 'Senate'
    ? 'U.S. Senate · ' + rep.state
    : 'U.S. House · ' + rep.state + (rep.district ? ' District ' + rep.district : '');
  const profileTarget = openLinksInNewTab ? '_blank' : undefined;
  const profileRel = openLinksInNewTab ? 'noreferrer' : undefined;

  return <article
    aria-label={'Contact ' + rep.display_name + ' about ' + billContext.billNumber}
    style={{
      display: 'flex',
      minWidth: 0,
      flexDirection: 'column',
      gap: 16,
      borderRadius: 14,
      border: '1px solid #343d52',
      background: '#171d2d',
      padding: 18,
    }}
  >
    <div style={{ display: 'flex', minWidth: 0, alignItems: 'center', gap: 14 }}>
      <RepresentativePortrait rep={rep} size={64} radius={12} />
      <div style={{ minWidth: 0, flex: 1 }}>
        <h3 style={{ fontFamily: "'Inter', sans-serif", fontSize: 18, fontWeight: 800, lineHeight: 1.25, color: '#f5f7fb' }}>
          {rep.display_name}
        </h3>
        <p style={{ marginTop: 4, fontSize: 13, fontWeight: 700, color: partyToken(rep.party) }}>
          {partyLabel(rep.party)}
        </p>
        <p style={{ marginTop: 3, fontSize: 13, lineHeight: 1.45, color: '#b7c2d7' }}>{office}</p>
      </div>
    </div>

    <div style={{ minHeight: 78, borderRadius: 11, border: '1px solid #30394d', background: '#232b40', padding: '12px 14px' }}>
      {vote ? <>
        <p style={{ fontFamily: "'JetBrains Mono', monospace", fontSize: 10, fontWeight: 800, letterSpacing: '.08em', textTransform: 'uppercase', color: '#aebbd1' }}>
          Recorded position on {billContext.billNumber}
        </p>
        <strong style={{ display: 'block', marginTop: 7, fontSize: 18, color: positionColor }}>
          {position || 'Position recorded'}
        </strong>
        {vote.vote_date && <span style={{ display: 'block', marginTop: 4, fontSize: 12, color: '#9eabbc' }}>{vote.vote_date}</span>}
      </> : <>
        <p style={{ fontFamily: "'JetBrains Mono', monospace", fontSize: 10, fontWeight: 800, letterSpacing: '.08em', textTransform: 'uppercase', color: '#aebbd1' }}>
          {billContext.billNumber}
        </p>
        <p style={{ marginTop: 7, fontSize: 14, lineHeight: 1.5, color: '#d5dce7' }}>
          No recorded vote on this bill yet.
        </p>
      </>}
    </div>

    <div style={{ marginTop: 'auto', display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 10 }}>
      <RepresentativeActPanel
        personId={rep.person_id}
        displayName={rep.display_name}
        issueSlug={issueSlug}
        billContext={billContext}
        openLinksInNewTab={openLinksInNewTab}
        buttonVariant="compact"
      />
      {rep.profile_available === false && rep.official_url ? <a
        href={rep.official_url}
        target="_blank"
        rel="noreferrer"
        style={{ display: 'inline-flex', minHeight: 40, alignItems: 'center', gap: 6, borderRadius: 12, border: '1px solid #52617a', padding: '8px 14px', color: '#f4cf3f', fontSize: 13, fontWeight: 800, textDecoration: 'none' }}
      >
        Official profile <ExternalLink size={13} />
      </a> : <Link
        to={'/politics/people/' + rep.person_id}
        target={profileTarget}
        rel={profileRel}
        style={{ display: 'inline-flex', minHeight: 40, alignItems: 'center', gap: 6, borderRadius: 12, border: '1px solid #52617a', padding: '8px 14px', color: '#f4cf3f', fontSize: 13, fontWeight: 800, textDecoration: 'none' }}
      >
        Full profile <ExternalLink size={13} />
      </Link>}
    </div>
  </article>;
}

function StateLegislatureLink({ state }: { state?: string | null }) {
  if (!state) return null;
  return <div
    style={{
      marginTop: 18,
      marginBottom: 16,
      borderRadius: 12,
      border: '1px solid var(--color-border)',
      background: 'var(--color-surface)',
      padding: 16,
      display: 'flex',
      alignItems: 'center',
      justifyContent: 'space-between',
      gap: 12,
      flexWrap: 'wrap',
    }}
  >
    <div>
      <p style={{ fontFamily: "'Inter', sans-serif", fontSize: 14, fontWeight: 600, color: 'var(--color-text-1)' }}>
        Explore {state} state legislature
      </p>
      <p style={{ marginTop: 2, fontFamily: "'Inter', sans-serif", fontSize: 12, color: 'var(--color-text-3)' }}>
        Browse state-level legislators and bills
      </p>
    </div>
    <Link
      to={'/politics/states/' + state.toLowerCase()}
      style={{ display: 'inline-flex', alignItems: 'center', gap: 6, borderRadius: 10, background: 'var(--color-accent-dim)', border: '1px solid var(--color-border)', color: 'var(--color-accent-text)', fontFamily: "'Inter', sans-serif", fontSize: 12, fontWeight: 600, padding: '8px 14px', textDecoration: 'none' }}
    >
      <MapPin size={14} />
      State data
    </Link>
  </div>;
}

// ?? Page ??

const GOVERNMENT_GROUPS: Array<{
  key: GovernmentOfficial['group'];
  eyebrow: string;
  title: string;
  description: string;
}> = [
  { key: 'county_city', eyebrow: 'Closest to home', title: 'County and city government', description: 'County executives, councils, mayors, sheriffs, prosecutors, and other local offices representing this address.' },
  { key: 'school', eyebrow: 'Local education', title: 'School-board offices', description: 'The elected or appointed officials responsible for the public-school district serving this address.' },
  { key: 'judicial', eyebrow: 'Courts and justice', title: 'Judicial offices', description: 'Judges and other justice-system officials returned for this address.' },
  { key: 'statewide', eyebrow: 'Statewide', title: 'State executive offices', description: 'Governor, lieutenant governor, attorney general, comptroller, and other statewide offices where available.' },
  { key: 'state_legislature', eyebrow: 'Your districts', title: 'State legislature', description: 'The state senator and lower-chamber legislators representing this exact address.' },
  { key: 'other', eyebrow: 'Additional districts', title: 'Other elected offices', description: 'Special-district and additional public offices returned for this address.' },
];

function GovernmentOfficialRow({ official }: { official: GovernmentOfficial }) {
  const phone = official.contacts?.phone || '';
  const email = official.contacts?.email || '';
  const officeUrl = official.contacts?.contact_url || official.contacts?.office_url || '';
  const districtLabel = official.district?.label || official.district?.city || official.district?.state || '';

  return <article className="flex flex-col gap-4 rounded-xl border border-slate-700 bg-slate-900/70 p-4 sm:flex-row sm:items-center sm:p-5" aria-label={`${official.title}: ${official.display_name}`}>
    <div className="flex min-w-0 flex-1 items-center gap-4">
      <div className="relative grid h-16 w-16 shrink-0 place-items-center overflow-hidden rounded-xl border border-slate-600 bg-slate-800 text-lg font-black text-slate-200">
        {initials(official.display_name)}
        {official.photo_url && <img src={official.photo_url} alt="" loading="lazy" className="absolute inset-0 h-full w-full object-cover object-top" onError={(event) => { event.currentTarget.style.display = 'none'; }} />}
      </div>
      <div className="min-w-0">
        <p className="text-xs font-extrabold uppercase tracking-[0.14em] text-amber-300">{official.title}</p>
        <h3 className="mt-1 text-lg font-extrabold text-white">{official.display_name}</h3>
        <p className="mt-1 text-sm text-slate-400">{[official.party, districtLabel].filter(Boolean).join(' � ') || 'Official office record'}</p>
      </div>
    </div>
    <div className="flex flex-wrap gap-2 sm:max-w-[46%] sm:justify-end">
      {phone && <a href={`tel:${phone.replace(/[^+\d]/g, '')}`} className="inline-flex min-h-11 items-center gap-2 rounded-lg bg-emerald-500 px-3 text-sm font-black text-slate-950"><Phone className="h-4 w-4" aria-hidden="true" /> Call office</a>}
      {email && <a href={`mailto:${email}`} className="inline-flex min-h-11 items-center gap-2 rounded-lg border border-slate-600 bg-slate-800 px-3 text-sm font-bold text-white"><Mail className="h-4 w-4" aria-hidden="true" /> Email</a>}
      {officeUrl && <a href={officeUrl} target="_blank" rel="noreferrer" className="inline-flex min-h-11 items-center gap-2 rounded-lg border border-slate-600 bg-slate-800 px-3 text-sm font-bold text-white"><ExternalLink className="h-4 w-4" aria-hidden="true" /> Official profile</a>}
      {!phone && !email && !officeUrl && <span className="inline-flex min-h-11 items-center rounded-lg border border-slate-700 px-3 text-sm font-semibold text-slate-400">Contact details pending</span>}
    </div>
  </article>;
}

export default function RepresentativeLookupPage() {
  const [searchParams] = useSearchParams();
  const isEmbedded = searchParams.get('embed') === '1';
  const billContext = useMemo(() => parseBillActionContext(searchParams), [searchParams]);
  const issueSlug = billContext?.issueSlug || searchParams.get('issue')?.trim() || '';
  const isLocalGovernmentFlow = searchParams.get('local') === '1' || (!billContext && !issueSlug);
  const journeyZip = normalizeZip(searchParams.get('zip'));
  const profileZip = useProfileZip();
  const initialZip = journeyZip || profileZip;
  const [zip, setZip] = useState(initialZip);
  const [submittedZip, setSubmittedZip] = useState('');
  const [reps, setReps] = useState<Representative[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [dataUnavailable, setDataUnavailable] = useState(false);
  const [resolvedState, setResolvedState] = useState('');
  const [districtResolutionRequired, setDistrictResolutionRequired] = useState(false);
  const [generatedAt, setGeneratedAt] = useState('');
  const [searched, setSearched] = useState(false);
  const [showZipEditor, setShowZipEditor] = useState(!initialZip);
  const [selectedRecordLoading, setSelectedRecordLoading] = useState(false);
  const [selectedRepresentativeId, setSelectedRepresentativeId] = useState('');
  const [addressForm, setAddressForm] = useState({ street: '', city: '', state: '', zipCode: initialZip });
  const [governmentData, setGovernmentData] = useState<GovernmentLookupResponse | null>(null);
  const [governmentLoading, setGovernmentLoading] = useState(false);
  const [governmentError, setGovernmentError] = useState<string | null>(null);
  const [governmentSearched, setGovernmentSearched] = useState(false);
  const pageRef = useRef<HTMLDivElement | null>(null);
  const representativeSelectorRef = useRef<HTMLElement | null>(null);
  const promiseCacheRef = useRef(new Map<string, PromiseItem[]>());

  useEmbeddedFrameHeight(isEmbedded, 'representatives', pageRef);

  const doSearch = async (zipCode: string) => {
    const cleaned = zipCode.trim().replace(/\D/g, '').slice(0, 5);
    if (cleaned.length < 5) return;

    setZip(cleaned);
    setLoading(true);
    setError(null);
    setDataUnavailable(false);
    setResolvedState('');
    setDistrictResolutionRequired(false);
    setSearched(true);
    setSubmittedZip(cleaned);
    setShowZipEditor(false);

    try {
      // GET /lookup/{zip} returns the district-specific House rep + the
      // two senators for that ZIP (3 reps total). The previous
      // implementation called /representatives?zip= which falls back to
      // *all* members of the state when district resolution isn't done
      // - that produced the "15 reps for MI-2" bug. Now we hit the
      // district-aware endpoint and adapt the shape.
      let data = readCachedLookup(cleaned);
      if (!data) {
        const controller = new AbortController();
        const timeoutId = window.setTimeout(() => controller.abort(), LOOKUP_TIMEOUT_MS);
        let res: Response;
        try {
          res = await fetchLookupWithRetry(
            `${getApiBaseUrl()}/lookup/${encodeURIComponent(cleaned)}`,
            controller.signal,
          );
        } finally {
          window.clearTimeout(timeoutId);
        }
        if (res.status === 404) {
          setDataUnavailable(true);
          setReps([]);
          return;
        }
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const freshData = keepOnlyZipSpecificRepresentatives(await res.json() as LookupPayload);
        data = freshData;
        writeCachedLookup(cleaned, freshData);
      } else {
        data = keepOnlyZipSpecificRepresentatives(data);
      }
      const rawReps: any[] = Array.isArray(data?.representatives) ? data.representatives : [];
      setResolvedState(String(data?.state || ''));
      setGeneratedAt(String(data?.generated_at || ''));
      setDistrictResolutionRequired(data?.district_resolution_required === true);
      const adapted: Representative[] = rawReps.map((r) => ({
        person_id: String(r.person_id || ''),
        // /lookup returns `name`; the rest of the page expects `display_name`
        display_name: String(r.display_name || r.name || ''),
        party: String(r.party || ''),
        chamber: String(r.chamber || ''),
        state: String(r.state || data?.state || ''),
        district: r.district ?? null,
        photo_url: r.photo_url ?? null,
        bioguide_id: r.bioguide_id ? String(r.bioguide_id).toUpperCase() : null,
        is_active: r.is_active !== false,
        profile_available: r.profile_available !== false,
        official_url: r.official_url ?? null,
        votes: Array.isArray(r.votes) ? r.votes : [],
        bills: Array.isArray(r.bills) ? r.bills : [],
        election_forecasts: Array.isArray(r.election_forecasts) ? r.election_forecasts : [],
        promises: [],
        committees: Array.isArray(r.committees) ? r.committees : [],
        trades: Array.isArray(r.trades) ? r.trades : [],
        donors: Array.isArray(r.donors) ? r.donors : [],
        anomalies: Array.isArray(r.anomalies) ? r.anomalies : [],
        sources: Array.isArray(r.sources) ? r.sources : [],
      }));
      setReps(adapted);
      setDataUnavailable(adapted.length === 0);
    } catch (err) {
      console.warn('[RepresentativeLookupPage] zip lookup failed:', err);
      const timedOut = err instanceof DOMException && err.name === 'AbortError';
      const detail = timedOut
        ? 'The representative service took longer than 20 seconds'
        : err instanceof Error ? err.message : '';
      setError(
        detail
          ? `Unable to load data (${detail}). Please try again.`
          : 'Unable to load data. Please try again.',
      );
      setReps([]);
    } finally {
      setLoading(false);
    }
  };

  // Prefer an explicit journey ZIP, otherwise use the signed-in user's
  // saved profile ZIP as soon as AuthContext restores it.
  useEffect(() => {
    const preferredZip = journeyZip || profileZip;
    if (isLocalGovernmentFlow || !preferredZip || submittedZip) return;
    setZip(preferredZip);
    void doSearch(preferredZip);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isLocalGovernmentFlow, journeyZip, profileZip]);

  // In the embedded ACT flow, reuse the ZIP entered in Step 1 and load
  // representatives immediately so the user never has to enter it twice.
  useEffect(() => {
    if (!isEmbedded) return;
    const receiveZip = (event: MessageEvent) => {
      if (event.origin !== window.location.origin || event.data?.type !== 'wtp:act-zip') return;
      const sharedZip = String(event.data.zip || '').replace(/\D/g, '').slice(0, 5);
      if (sharedZip.length !== 5) return;
      if (isLocalGovernmentFlow) {
        setAddressForm((current) => ({ ...current, zipCode: sharedZip }));
      } else {
        void doSearch(sharedZip);
      }
    };
    window.addEventListener('message', receiveZip);
    return () => window.removeEventListener('message', receiveZip);
    // doSearch uses only component state setters and the current API base.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isEmbedded, isLocalGovernmentFlow]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    doSearch(zip);
  };

  const handleGovernmentLookup = async (event: React.FormEvent) => {
    event.preventDefault();
    const street = addressForm.street.trim();
    const city = addressForm.city.trim();
    const state = addressForm.state.trim().toUpperCase();
    const zipCode = addressForm.zipCode.replace(/\D/g, '').slice(0, 5);
    if (street.length < 3 || city.length < 2 || state.length !== 2 || zipCode.length !== 5) return;

    setGovernmentLoading(true);
    setGovernmentError(null);
    setGovernmentSearched(true);
    setAddressForm({ street, city, state, zipCode });
    try {
      const [response] = await Promise.all([
        fetch(`${getApiBaseUrl()}/lookup/address`, {
          method: 'POST',
          cache: 'no-store',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ street, city, state, zip_code: zipCode }),
        }),
        doSearch(zipCode),
      ]);
      if (!response.ok) {
        const payload = await response.json().catch(() => ({}));
        throw new Error(String(payload?.detail || `HTTP ${response.status}`));
      }
      const payload = await response.json() as GovernmentLookupResponse;
      setGovernmentData(payload);
      if (window.parent !== window) {
        window.parent.postMessage({ type: 'wtp:act-zip', zip: zipCode }, window.location.origin);
      }
    } catch (lookupError) {
      setGovernmentData(null);
      setGovernmentError(lookupError instanceof Error ? lookupError.message : 'Unable to load your local officials. Please try again.');
    } finally {
      setGovernmentLoading(false);
    }
  };

  const isValidZip = zip.trim().replace(/\D/g, '').length >= 5;
  const orderedReps = useMemo(() => prioritizeRepresentativesForBill(reps, billContext), [billContext, reps]);
  const orderedRepIds = useMemo(
    () => orderedReps.map((rep) => rep.person_id).filter(Boolean).join(','),
    [orderedReps],
  );
  const selectedRepresentativeIndex = Math.max(
    0,
    orderedReps.findIndex((representative) => representative.person_id === selectedRepresentativeId),
  );
  const selectedRepresentative = orderedReps[selectedRepresentativeIndex];

  useEffect(() => {
    setSelectedRepresentativeId((current) => (
      orderedReps.some((representative) => representative.person_id === current)
        ? current
        : orderedReps[0]?.person_id || ''
    ));
  }, [orderedRepIds, orderedReps]);

  const selectRepresentative = (index: number, returnToSelector = false) => {
    const representative = orderedReps[index];
    if (!representative) return;
    setSelectedRepresentativeId(representative.person_id);
    if (returnToSelector) {
      window.requestAnimationFrame(() => {
        const selector = representativeSelectorRef.current;
        if (selector && typeof selector.scrollIntoView === 'function') {
          selector.scrollIntoView({ behavior: 'smooth', block: 'start' });
        }
      });
    }
  };

  useEffect(() => {
    if (billContext || !orderedRepIds) return;
    const personIds = orderedRepIds.split(',');
    const missingPersonIds = personIds.filter((personId) => !promiseCacheRef.current.has(personId));
    if (!missingPersonIds.length) return;

    let cancelled = false;
    setSelectedRecordLoading(true);
    void Promise.all(
      missingPersonIds.map(async (personId) => {
        const promises = await fetchPromises({ person_id: personId, limit: 3, sort: 'newest' })
          .then((result) => Array.isArray(result.items) ? result.items : [])
          .catch(() => [] as PromiseItem[]);
        return [personId, promises] as const;
      }),
    )
      .then((entries) => {
        if (cancelled) return;
        entries.forEach(([personId, promises]) => promiseCacheRef.current.set(personId, promises));
        const promisesByPerson = new Map(entries);
        setReps((current) => current.map((representative) => {
          const promises = promisesByPerson.get(representative.person_id);
          return promises ? { ...representative, promises } : representative;
        }));
      })
      .finally(() => {
        if (!cancelled) setSelectedRecordLoading(false);
      });

    return () => { cancelled = true; };
  }, [billContext, orderedRepIds]);

  const governmentFormReady = addressForm.street.trim().length >= 3
    && addressForm.city.trim().length >= 2
    && addressForm.state.trim().length === 2
    && addressForm.zipCode.replace(/\D/g, '').length === 5;
  const officialsForGroup = (key: GovernmentOfficial['group']) => {
    const grouped = governmentData?.groups?.[key];
    if (Array.isArray(grouped)) return grouped;
    return (governmentData?.officials || []).filter((official) => official.group === key);
  };

  if (isLocalGovernmentFlow) {
    const visibleGroups = GOVERNMENT_GROUPS
      .map((group) => ({ ...group, officials: officialsForGroup(group.key) }))
      .filter((group) => group.officials.length > 0);

    return <div ref={pageRef} className="modern-theme-page min-h-[420px] bg-[#0b111b] px-3 py-5 text-slate-100 sm:px-6 sm:py-7">
      <div className="mx-auto max-w-5xl">
        <header className="rounded-2xl border border-slate-700 bg-slate-950/70 p-5 sm:p-7">
          <div className="flex items-start gap-4">
            <span className="grid h-11 w-11 shrink-0 place-items-center rounded-xl bg-amber-400 text-slate-950"><Building2 className="h-6 w-6" aria-hidden="true" /></span>
            <div>
              <p className="text-xs font-extrabold uppercase tracking-[0.18em] text-amber-300">Your government</p>
              <h1 className="mt-2 text-2xl font-black tracking-tight text-white sm:text-3xl">Find every official who represents this address</h1>
              <p className="mt-2 max-w-3xl text-sm leading-6 text-slate-300 sm:text-base">Local decisions affect your roads, schools, police, zoning, taxes, and daily life. We show those offices first, then your state and federal representatives.</p>
            </div>
          </div>

          <form onSubmit={handleGovernmentLookup} className="mt-6 grid gap-3 sm:grid-cols-12" aria-label="Find my local and state officials" aria-describedby="government-address-help">
            <label className="sm:col-span-5">
              <span className="mb-1.5 block text-xs font-bold text-slate-300">Street address</span>
              <input required minLength={3} value={addressForm.street} onChange={(event) => setAddressForm((current) => ({ ...current, street: event.target.value }))} autoComplete="street-address" placeholder="123 Main Street" className="min-h-12 w-full rounded-xl border border-slate-600 bg-slate-900 px-3 text-base text-white outline-none focus:border-amber-300" />
            </label>
            <label className="sm:col-span-3">
              <span className="mb-1.5 block text-xs font-bold text-slate-300">City</span>
              <input required minLength={2} value={addressForm.city} onChange={(event) => setAddressForm((current) => ({ ...current, city: event.target.value }))} autoComplete="address-level2" placeholder="City" className="min-h-12 w-full rounded-xl border border-slate-600 bg-slate-900 px-3 text-base text-white outline-none focus:border-amber-300" />
            </label>
            <label className="sm:col-span-2">
              <span className="mb-1.5 block text-xs font-bold text-slate-300">State</span>
              <input required pattern="[A-Z]{2}" value={addressForm.state} onChange={(event) => setAddressForm((current) => ({ ...current, state: event.target.value.replace(/[^A-Za-z]/g, '').slice(0, 2).toUpperCase() }))} autoComplete="address-level1" placeholder="MD" maxLength={2} className="min-h-12 w-full rounded-xl border border-slate-600 bg-slate-900 px-3 text-base uppercase text-white outline-none focus:border-amber-300" />
            </label>
            <label className="sm:col-span-2">
              <span className="mb-1.5 block text-xs font-bold text-slate-300">ZIP</span>
              <input required pattern="[0-9]{5}" value={addressForm.zipCode} onChange={(event) => setAddressForm((current) => ({ ...current, zipCode: event.target.value.replace(/\D/g, '').slice(0, 5) }))} autoComplete="postal-code" inputMode="numeric" placeholder="21136" maxLength={5} className="min-h-12 w-full rounded-xl border border-slate-600 bg-slate-900 px-3 text-base text-white outline-none focus:border-amber-300" />
            </label>
            <p id="government-address-help" className="text-sm text-slate-300 sm:col-span-12">Enter a street address, city, two-letter state code, and five-digit ZIP code.</p>
            <div className="sm:col-span-12 sm:flex sm:items-center sm:justify-between sm:gap-4">
              <p className="text-xs leading-5 text-slate-400">Your raw address is used for this lookup but is not stored or logged. A private hash allows cached results without keeping the address.</p>
              <button type="submit" disabled={!governmentFormReady || governmentLoading} className="mt-3 inline-flex min-h-12 w-full shrink-0 items-center justify-center gap-2 rounded-xl bg-amber-400 px-5 text-sm font-black text-slate-950 disabled:cursor-not-allowed disabled:opacity-40 sm:mt-0 sm:w-auto"><Search className="h-4 w-4" aria-hidden="true" /> {governmentLoading ? 'Finding officials.' : 'Find my officials'}</button>
            </div>
          </form>
        </header>

        {governmentLoading && <div role="status" className="mt-5 animate-pulse space-y-3" aria-label="Finding local and state officials"><div className="h-20 rounded-xl bg-slate-800" /><div className="h-28 rounded-xl bg-slate-800" /><div className="h-28 rounded-xl bg-slate-800" /></div>}

        {!governmentLoading && governmentError && <div role="alert" className="mt-5 rounded-xl border border-red-400/30 bg-red-500/10 p-4 text-sm text-red-100"><strong className="block font-black">We could not load the local offices.</strong><span className="mt-1 block">{governmentError}</span></div>}

        {!governmentLoading && governmentSearched && governmentData && <>
          <nav aria-label="Government levels" className="mt-5 flex gap-2 overflow-x-auto rounded-xl border border-slate-700 bg-slate-950/70 p-2">
            {visibleGroups.map((group) => <a key={group.key} href={`#official-group-${group.key}`} className="whitespace-nowrap rounded-lg bg-slate-800 px-3 py-2 text-xs font-extrabold text-slate-200">{group.title} � {group.officials.length}</a>)}
            {orderedReps.length > 0 && <a href="#official-group-federal" className="whitespace-nowrap rounded-lg bg-slate-800 px-3 py-2 text-xs font-extrabold text-slate-200">Congress � {orderedReps.length}</a>}
          </nav>

          <div className="mt-5 space-y-7">
            {visibleGroups.map((group) => <section id={`official-group-${group.key}`} key={group.key} aria-labelledby={`official-group-${group.key}-heading`} className="scroll-mt-4">
              <div className="mb-3 flex items-start gap-3">
                <span className="mt-0.5 grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-slate-800 text-amber-300">{group.key === 'school' ? <School className="h-5 w-5" aria-hidden="true" /> : <Landmark className="h-5 w-5" aria-hidden="true" />}</span>
                <div><p className="text-[10px] font-extrabold uppercase tracking-[0.17em] text-amber-300">{group.eyebrow}</p><h2 id={`official-group-${group.key}-heading`} className="mt-1 text-xl font-black text-white">{group.title}</h2><p className="mt-1 text-sm leading-5 text-slate-400">{group.description}</p></div>
              </div>
              <div className="space-y-3">{group.officials.map((official) => <GovernmentOfficialRow key={official.id} official={official} />)}</div>
            </section>)}

            {orderedReps.length > 0 && <section id="official-group-federal" aria-labelledby="official-group-federal-heading" className="scroll-mt-4">
              <div className="mb-3 flex items-start gap-3"><span className="mt-0.5 grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-slate-800 text-amber-300"><Users className="h-5 w-5" aria-hidden="true" /></span><div><p className="text-[10px] font-extrabold uppercase tracking-[0.17em] text-amber-300">Federal</p><h2 id="official-group-federal-heading" className="mt-1 text-xl font-black text-white">Members of Congress</h2><p className="mt-1 text-sm leading-5 text-slate-400">Your U.S. House member and senators, with direct links to their WeThePeople records and promises.</p></div></div>
              <div className="space-y-3">{orderedReps.map((representative) => <article key={representative.person_id} className="flex flex-col gap-4 rounded-xl border border-slate-700 bg-slate-900/70 p-4 sm:flex-row sm:items-center sm:p-5" aria-label={`${chamberLabel(representative.chamber)}: ${representative.display_name}`}>
                <div className="flex min-w-0 flex-1 items-center gap-4"><RepresentativePortrait rep={representative} size={64} radius={12} /><div className="min-w-0"><p className="text-xs font-extrabold uppercase tracking-[0.14em] text-amber-300">U.S. {chamberLabel(representative.chamber)}{representative.district ? ` � District ${representative.district}` : ''}</p><h3 className="mt-1 text-lg font-extrabold text-white">{representative.display_name}</h3><p className="mt-1 text-sm text-slate-400">{partyLabel(representative.party)}</p></div></div>
                <div className="flex flex-wrap gap-2 sm:justify-end"><RepresentativeActPanel personId={representative.person_id} displayName={representative.display_name} openLinksInNewTab /><Link to={`/promises?search=${encodeURIComponent(representative.display_name)}`} target="_blank" rel="noreferrer" className="inline-flex min-h-11 items-center rounded-lg border border-slate-600 bg-slate-800 px-3 text-sm font-bold text-white">Promises</Link><Link to={`/politics/people/${representative.person_id}`} target="_blank" rel="noreferrer" className="inline-flex min-h-11 items-center rounded-lg border border-slate-600 bg-slate-800 px-3 text-sm font-bold text-white">Profile</Link></div>
              </article>)}</div>
            </section>}
          </div>

          {visibleGroups.length === 0 && orderedReps.length === 0 && <div className="mt-5 rounded-xl border border-slate-700 bg-slate-900 p-5 text-sm text-slate-300">No elected officials were returned for this address. Check the address and try again.</div>}
          <p className="mt-6 text-xs leading-5 text-slate-500">Local-office coverage varies by jurisdiction. Contact links come from Cicero and the officials' published office records.</p>
        </>}
      </div>
    </div>;
  }

  return (
    <div
      ref={pageRef}
      className="modern-theme-page"
      style={{
        minHeight: isEmbedded ? undefined : '100vh',
        background: 'var(--color-bg)',
        color: 'var(--color-text-1)',
      }}
    >
      {!isEmbedded && <PoliticsSectorHeader />}

      <div
        style={{
          maxWidth: 1400,
          margin: '0 auto',
          padding: isEmbedded ? 'clamp(16px, 5vw, 30px) clamp(12px, 5vw, 24px) 48px' : '40px 24px 64px',
        }}
      >
        {/* Header */}
        <motion.div
          initial={{ opacity: 0, y: 20 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.6, delay: 0.1 }}
          style={{ marginBottom: isEmbedded ? 24 : 36 }}
        >
          <p
            style={{
              fontFamily: "'JetBrains Mono', 'Fira Code', monospace",
              fontSize: 11,
              fontWeight: 600,
              letterSpacing: '0.3em',
              textTransform: 'uppercase',
              color: 'var(--color-text-3)',
              marginBottom: 10,
            }}
          >
            Find your rep
          </p>
          <h1
            style={{
              fontFamily: "Inter, -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif",
              fontWeight: 700,
              letterSpacing: '-0.045em',
              fontSize: isEmbedded ? 'clamp(32px, 5vw, 44px)' : 'clamp(36px, 5vw, 52px)',
              lineHeight: 1.05,
              color: 'var(--color-text-1)',
              marginBottom: 12,
            }}
          >
            Who represents you?
          </h1>
          <p
            style={{
              fontFamily: "'Inter', sans-serif",
              fontSize: 15,
              color: 'var(--color-text-2)',
              lineHeight: 1.6,
              maxWidth: 640,
            }}
          >
            Enter your zip code to find your congressional representatives. See their voting records, legislative activity, and financial data.
          </p>
          {issueSlug && (
            <p style={{ marginTop: 12, fontFamily: "'Inter', sans-serif", fontSize: 13, color: 'var(--color-text-2)' }}>
              Looking up representatives for this issue journey.{' '}
              <Link to={`/issues/${encodeURIComponent(issueSlug)}`} target={isEmbedded ? '_blank' : undefined} rel={isEmbedded ? 'noreferrer' : undefined} style={{ color: 'var(--color-accent-text)' }}>
                Return to official evidence
              </Link>
            </p>
          )}
          {billContext && <section aria-label="Selected bill" style={{ marginTop: 18, maxWidth: 760, borderRadius: 14, border: '1px solid var(--color-border)', background: 'var(--color-surface)', padding: '16px 18px' }}>
            <p style={{ fontFamily: "'JetBrains Mono', monospace", fontSize: 10, fontWeight: 700, letterSpacing: '0.12em', textTransform: 'uppercase', color: 'var(--color-accent-text)' }}>Selected legislation</p>
            <h2 style={{ marginTop: 6, fontFamily: "'Inter', sans-serif", fontSize: 18, lineHeight: 1.45, fontWeight: 750, color: 'var(--color-text-1)' }}>Contact your representatives about {billContextLabel(billContext)}.</h2>
            <p style={{ marginTop: 6, fontFamily: "'Inter', sans-serif", fontSize: 12, lineHeight: 1.55, color: 'var(--color-text-3)' }}>Bill ID: {billContext.billId}. The bill and {issueSlug.replaceAll('-', ' ')} issue context will stay attached while you choose an office.</p>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 14, marginTop: 10 }}><Link to={`/politics/bill/${encodeURIComponent(billContext.billId)}`} style={{ color: 'var(--color-accent-text)', fontSize: 12, fontWeight: 700 }}>View selected bill</Link><Link to={`/issues/${encodeURIComponent(issueSlug)}#legislation`} style={{ color: 'var(--color-accent-text)', fontSize: 12, fontWeight: 700 }}>Return to issue guide</Link></div>
          </section>}
        </motion.div>

        {/* Search form */}
        <motion.div
          initial={{ opacity: 0, y: 20 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.5, delay: 0.2 }}
          style={{ marginBottom: isEmbedded ? 28 : 36 }}
        >
          {showZipEditor ? <form
            onSubmit={handleSubmit}
            style={{ display: 'flex', gap: 12, maxWidth: 520, flexWrap: 'wrap' }}
          >
            <div style={{ position: 'relative', flex: 1, minWidth: 260 }}>
              <MapPin
                size={16}
                style={{
                  position: 'absolute',
                  left: 16,
                  top: '50%',
                  transform: 'translateY(-50%)',
                  color: 'var(--color-text-3)',
                  pointerEvents: 'none',
                }}
              />
              <input
                type="text"
                value={zip}
                onChange={(e) => setZip(e.target.value)}
                placeholder="Enter your zip code (e.g. 90210)"
                maxLength={10}
                style={{
                  width: '100%',
                  borderRadius: 12,
                  border: '1px solid var(--color-border)',
                  background: '#171a1f',
                  padding: '13px 16px 13px 44px',
                  fontFamily: "'JetBrains Mono', 'Fira Code', monospace",
                  fontSize: 17,
                  letterSpacing: '0.08em',
                  color: 'var(--color-text-1)',
                  outline: 'none',
                  transition: 'border-color 150ms',
                }}
                onFocus={(e) => { e.currentTarget.style.borderColor = 'var(--color-accent)'; }}
                onBlur={(e) => { e.currentTarget.style.borderColor = 'var(--color-border)'; }}
              />
            </div>
            <button
              type="submit"
              disabled={!isValidZip || loading}
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: 8,
                borderRadius: 12,
                background: '#292d33',
                color: '#f4f6f8',
                fontFamily: "'Inter', sans-serif",
                fontSize: 13,
                fontWeight: 700,
                letterSpacing: '-0.01em',
                padding: '13px 24px',
                border: 'none',
                cursor: !isValidZip || loading ? 'not-allowed' : 'pointer',
                opacity: !isValidZip || loading ? 0.4 : 1,
                transition: 'opacity 150ms',
              }}
            >
              <Search size={15} />
              Look up
            </button>
          </form> : <div role="status" style={{ display: 'flex', maxWidth: 520, flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: 12, borderRadius: 12, border: '1px solid var(--color-border)', background: 'var(--color-surface)', padding: '12px 14px' }}><span style={{ fontFamily: "'Inter', sans-serif", fontSize: 13, color: 'var(--color-text-2)' }}>Using ZIP <strong style={{ color: 'var(--color-text-1)' }}>{submittedZip || journeyZip}</strong>{journeyZip ? ' from your bill action.' : '.'}</span><button type="button" onClick={() => setShowZipEditor(true)} style={{ minHeight: 38, borderRadius: 9, border: '1px solid var(--color-border)', background: '#292d33', padding: '8px 13px', color: '#f4f6f8', fontSize: 12, fontWeight: 700, cursor: 'pointer' }}>Change ZIP</button></div>}
        </motion.div>

        {/* Loading */}
        {loading && <div role="status" aria-label="Looking up representatives" className="animate-pulse" style={{ padding: '8px 0 24px' }}>
          <span className="sr-only">Looking up representatives</span>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 240px), 1fr))', gap: 14 }}>
            {[0, 1, 2].map((item) => <div key={item} style={{ minHeight: 178, borderRadius: 14, border: '1px solid var(--color-border)', background: 'var(--color-surface)' }} />)}
          </div>
          <div style={{ minHeight: 300, marginTop: 18, borderRadius: 18, border: '1px solid var(--color-border)', background: 'var(--color-surface)' }} />
        </div>}

        {/* Error state */}
        {!loading && searched && error && !dataUnavailable && (
          <motion.div
            initial={{ opacity: 0, y: 20 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.5 }}
            style={{
              borderRadius: 12,
              border: '1px solid rgba(230,57,70,0.25)',
              background: 'rgba(230,57,70,0.08)',
              padding: '40px 24px',
              textAlign: 'center',
            }}
          >
            <AlertCircle size={36} style={{ color: 'rgba(230,57,70,0.5)', margin: '0 auto 14px' }} />
            <p
              style={{
                fontFamily: "'Inter', sans-serif",
                fontSize: 14,
                color: 'var(--color-red)',
              }}
            >
              {error}
            </p>
          </motion.div>
        )}

        {/* Data unavailable / coming soon */}
        {!loading && searched && dataUnavailable && (
          <motion.div
            initial={{ opacity: 0, y: 20 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.5 }}
            style={{
              borderRadius: 12,
              border: '1px solid var(--color-border)',
              background: 'var(--color-surface)',
              padding: '56px 24px',
              textAlign: 'center',
            }}
          >
            <MapPin size={44} style={{ color: 'var(--color-dem)', opacity: 0.3, margin: '0 auto 16px' }} />
            <h2
              style={{
                fontFamily: "'Playfair Display', Georgia, serif",
                fontStyle: 'italic',
                fontWeight: 900,
                fontSize: 'clamp(24px, 3vw, 32px)',
                color: 'var(--color-text-1)',
                marginBottom: 10,
              }}
            >
              Representative data is not yet available here
            </h2>
            <p
              style={{
                maxWidth: 440,
                margin: '0 auto',
                fontFamily: "'Inter', sans-serif",
                fontSize: 14,
                color: 'var(--color-text-2)',
                lineHeight: 1.6,
              }}
            >
              Zip code {submittedZip} resolves to {resolvedState || 'a U.S. state'}, but WeThePeople does not yet have current representatives for that state. Use the official congressional lookups below rather than changing a valid ZIP code.
            </p>
            <div style={{ marginTop: 28, display: 'flex', justifyContent: 'center', gap: 10, flexWrap: 'wrap' }}>
              <a
                href={`https://ziplook.house.gov/htbin/findrep_house?ZIP=${encodeURIComponent(submittedZip)}`}
                target="_blank"
                rel="noreferrer"
                style={{
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: 8,
                  borderRadius: 10,
                  background: 'var(--color-accent)',
                  color: '#07090C',
                  fontFamily: "'Inter', sans-serif",
                  fontSize: 13,
                  fontWeight: 700,
                  textTransform: 'uppercase',
                  letterSpacing: '0.06em',
                  padding: '10px 18px',
                  textDecoration: 'none',
                }}
              >
                <Users size={14} />
                Official House lookup
              </a>
              <a
                href={`https://www.senate.gov/senators/senators-contact.htm${resolvedState ? `?State=${encodeURIComponent(resolvedState)}` : ''}`}
                target="_blank"
                rel="noreferrer"
                style={{
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: 8,
                  borderRadius: 10,
                  border: '1px solid var(--color-border-hover)',
                  background: 'var(--color-surface-2)',
                  color: 'var(--color-text-1)',
                  fontFamily: "'Inter', sans-serif",
                  fontSize: 13,
                  fontWeight: 500,
                  padding: '10px 18px',
                  textDecoration: 'none',
                }}
              >
                Official Senate lookup
              </a>
            </div>
          </motion.div>
        )}

        {/* No results */}
        {!loading && searched && !dataUnavailable && reps.length === 0 && !error && (
          <motion.div
            initial={{ opacity: 0, y: 20 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.5 }}
            style={{
              borderRadius: 12,
              border: '1px solid var(--color-border)',
              background: 'var(--color-surface)',
              padding: '56px 24px',
              textAlign: 'center',
            }}
          >
            <AlertCircle size={36} style={{ color: 'var(--color-text-3)', margin: '0 auto 14px' }} />
            <p style={{ fontFamily: "'Inter', sans-serif", fontSize: 14, color: 'var(--color-text-2)' }}>
              No representatives found for zip code {submittedZip}.
            </p>
            <p
              style={{
                marginTop: 4,
                fontFamily: "'Inter', sans-serif",
                fontSize: 12,
                color: 'var(--color-text-3)',
              }}
            >
              Please check the zip code and try again.
            </p>
          </motion.div>
        )}

        {/* Results */}
        {!loading && reps.length > 0 && (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            transition={{ duration: 0.5 }}
          >
            <p
              style={{
                marginBottom: 10,
                fontFamily: "'JetBrains Mono', 'Fira Code', monospace",
                fontSize: 11,
                letterSpacing: '0.04em',
                color: 'var(--color-text-3)',
                textTransform: 'uppercase',
              }}
            >
              {reps.length} representative{reps.length !== 1 ? 's' : ''} for {submittedZip}
            </p>

            {/* State-level fallback banner - only render when the
                /lookup/{zip} endpoint couldn't resolve to a single
                House district and instead returned the full state
                delegation. The district-aware path returns 3 reps
                (1 House + 2 senators); anything more is a fallback. */}
            {districtResolutionRequired && (
              <div
                style={{
                  marginBottom: 16,
                  display: 'flex',
                  alignItems: 'flex-start',
                  gap: 10,
                  borderRadius: 10,
                  border: '1px solid var(--color-border)',
                  background: 'var(--color-accent-dim)',
                  padding: '12px 16px',
                }}
              >
                <AlertCircle size={15} style={{ marginTop: 2, color: 'var(--color-accent-text)', flexShrink: 0 }} />
                <p style={{ fontFamily: "'Inter', sans-serif", fontSize: 12, color: 'var(--color-text-2)', lineHeight: 1.55 }}>
                  <span style={{ fontWeight: 600, color: 'var(--color-text-1)' }}>House address needed</span> - This ZIP crosses House district boundaries. Your two senators are shown below.{' '}
                  <a
                    href={`https://ziplook.house.gov/htbin/findrep_house?ZIP=${encodeURIComponent(submittedZip)}`}
                    target="_blank"
                    rel="noreferrer"
                    style={{ color: 'var(--color-accent-text)', fontWeight: 600 }}
                  >
                    Enter your street address in the official House lookup
                  </a>{' '}
                  to identify your House representative.
                </p>
              </div>
            )}

            {billContext ? <>
              <section aria-labelledby="bill-contact-representatives-heading" style={{ marginTop: 22 }}>
                <div style={{ marginBottom: 14 }}>
                  <p style={{ fontFamily: "'JetBrains Mono', monospace", fontSize: 11, fontWeight: 800, letterSpacing: '.14em', textTransform: 'uppercase', color: '#f4cf3f' }}>
                    Federal bill action
                  </p>
                  <h2 id="bill-contact-representatives-heading" style={{ marginTop: 6, fontFamily: "'Inter', sans-serif", fontSize: 24, fontWeight: 800, color: '#f4f7fb' }}>
                    Contact your federal representatives
                  </h2>
                  <p style={{ marginTop: 7, maxWidth: 720, fontSize: 14, lineHeight: 1.6, color: '#b9c2cf' }}>
                    Choose an office below. Full voting, finance, forecast, and promise records remain available from each representative's profile.
                  </p>
                </div>
                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 270px), 1fr))', gap: 14, alignItems: 'stretch' }}>
                  {orderedReps.map((representative) => <BillContactRepresentativeCard
                    key={'bill-contact-' + representative.person_id}
                    rep={representative}
                    billContext={billContext}
                    issueSlug={issueSlug}
                    openLinksInNewTab={isEmbedded}
                  />)}
                </div>
              </section>
              <StateLegislatureLink state={orderedReps[0]?.state} />
            </> : <>
              <StateLegislatureLink state={orderedReps[0]?.state} />
            <nav aria-label="Representative action steps" className="mb-4 overflow-hidden rounded-xl border border-white/[0.07] bg-white/[0.025] px-3 py-3 sm:overflow-x-auto sm:px-4">
              <ol className="grid grid-cols-1 gap-2 sm:min-w-[620px] sm:grid-cols-[1fr_auto_1fr_auto_1fr] sm:items-center sm:gap-3">
                <li className="flex min-w-0 items-center gap-3">
                  <span className="grid h-8 w-8 shrink-0 place-items-center rounded-full bg-slate-200 text-xs font-black text-slate-950">1</span>
                  <span><span className="block text-[9px] font-bold uppercase tracking-[0.18em] text-slate-500">Choose</span><span className="block text-sm font-semibold text-slate-200">A representative</span></span>
                </li>
                <ArrowRight className="mx-auto h-4 w-4 rotate-90 text-slate-600 sm:h-5 sm:w-5 sm:rotate-0" aria-hidden="true" />
                <li className="flex min-w-0 items-center gap-3">
                  <span className="grid h-8 w-8 shrink-0 place-items-center rounded-full border border-white/10 bg-white/[0.05] text-xs font-black text-slate-300">2</span>
                  <span><span className="block text-[9px] font-bold uppercase tracking-[0.18em] text-slate-500">Review</span><span className="block text-sm font-semibold text-slate-200">Their public record</span></span>
                </li>
                <ArrowRight className="mx-auto h-4 w-4 rotate-90 text-slate-600 sm:h-5 sm:w-5 sm:rotate-0" aria-hidden="true" />
                <li className="flex min-w-0 items-center gap-3">
                  <span className="grid h-8 w-8 shrink-0 place-items-center rounded-full border border-white/10 bg-white/[0.05] text-xs font-black text-slate-300">3</span>
                  <span><span className="block text-[9px] font-bold uppercase tracking-[0.18em] text-slate-500">Then</span><span className="block text-sm font-semibold text-slate-200">Contact the office</span></span>
                </li>
              </ol>
            </nav>

            <section style={{ marginTop: 22 }} aria-labelledby="connected-records-heading">
              <div style={{ marginBottom: 12, display: 'flex', alignItems: 'flex-end', justifyContent: 'space-between', gap: 16, flexWrap: 'wrap' }}>
                <div>
                  <p style={{ fontFamily: "'JetBrains Mono', 'Fira Code', monospace", fontSize: 12, fontWeight: 700, letterSpacing: '.16em', textTransform: 'uppercase', color: '#aeb8c6' }}>
                    Connected public record
                  </p>
                  <h2 id="connected-records-heading" style={{ marginTop: 6, fontFamily: "'Inter', sans-serif", fontSize: 24, fontWeight: 780, color: '#f4f7fb' }}>
                    What they did-and what comes next
                  </h2>
                </div>
                <p style={{ maxWidth: 560, fontFamily: "'Inter', sans-serif", fontSize: 15, lineHeight: 1.6, color: '#b9c2cf' }}>
                  Votes, bills, forecasts, and oversight data are joined to the same verified person record used by ACT.
                </p>
              </div>
              {orderedReps.length > 0 && <nav
                ref={representativeSelectorRef}
                aria-label="Choose a representative"
                style={{
                  display: 'grid',
                  gridTemplateColumns: `repeat(${Math.min(orderedReps.length, 3)}, minmax(0, 1fr))`,
                  gap: 6,
                  marginBottom: 14,
                  padding: 6,
                  border: '1px solid #303845',
                  borderRadius: 14,
                  background: '#11161e',
                  scrollMarginTop: 96,
                }}
              >
                {orderedReps.map((representative, index) => {
                  const isSelected = index === selectedRepresentativeIndex;
                  return <button
                    key={`selector-${representative.person_id}`}
                    type="button"
                    aria-pressed={isSelected}
                    aria-controls="selected-representative-record"
                    onClick={() => selectRepresentative(index)}
                    style={{
                      minWidth: 0,
                      minHeight: 52,
                      border: isSelected ? '1px solid #facc15' : '1px solid transparent',
                      borderRadius: 10,
                      background: isSelected ? '#facc15' : '#1a202a',
                      color: isSelected ? '#231b00' : '#e1e7ef',
                      padding: '8px 6px',
                      fontFamily: "'Inter', sans-serif",
                      fontSize: 12,
                      fontWeight: 800,
                      lineHeight: 1.25,
                      overflowWrap: 'anywhere',
                      cursor: 'pointer',
                    }}
                  >
                    <span style={{ display: 'block', marginBottom: 3, fontFamily: "'JetBrains Mono', monospace", fontSize: 9, letterSpacing: '.09em', textTransform: 'uppercase', opacity: .72 }}>
                      Rep {index + 1}
                    </span>
                    {representative.display_name}
                  </button>;
                })}
              </nav>}
              <div id="selected-representative-record" aria-live="polite" style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
                {selectedRepresentative && (
                  <ConnectedRepresentativeRecord
                    key={`record-${selectedRepresentative.person_id}`}
                    rep={selectedRepresentative}
                    candidateIndex={selectedRepresentativeIndex + 1}
                    candidateTotal={orderedReps.length}
                    issueSlug={issueSlug}
                    billContext={billContext}
                    openLinksInNewTab={isEmbedded}
                  />
                )}
                {orderedReps.length > 1 && selectedRepresentative && (() => {
                  const nextIndex = (selectedRepresentativeIndex + 1) % orderedReps.length;
                  const nextRepresentative = orderedReps[nextIndex];
                  const wrapsToFirst = nextIndex === 0;
                  return <button
                    type="button"
                    onClick={() => selectRepresentative(nextIndex, true)}
                    style={{
                      display: 'flex',
                      width: '100%',
                      minHeight: 56,
                      alignItems: 'center',
                      justifyContent: 'space-between',
                      gap: 12,
                      border: '1px solid #3b4657',
                      borderRadius: 12,
                      background: '#1a202a',
                      color: '#f4f7fb',
                      padding: '10px 14px',
                      fontFamily: "'Inter', sans-serif",
                      textAlign: 'left',
                      cursor: 'pointer',
                    }}
                  >
                    <span>
                      <span style={{ display: 'block', fontFamily: "'JetBrains Mono', monospace", fontSize: 9, fontWeight: 750, letterSpacing: '.11em', textTransform: 'uppercase', color: '#aebbd1' }}>
                        {wrapsToFirst ? 'Back to first representative' : 'Next representative'}
                      </span>
                      <strong style={{ display: 'block', marginTop: 3, fontSize: 14 }}>{nextRepresentative.display_name}</strong>
                    </span>
                    <ArrowRight size={18} aria-hidden="true" style={{ flexShrink: 0, color: '#facc15' }} />
                  </button>;
                })()}
                {selectedRecordLoading && <p role="status" style={{ marginTop: 8, fontSize: 12, color: 'var(--color-text-3)' }}>Refreshing sourced promises for every representative...</p>}
              </div>
              {generatedAt && <p style={{ marginTop: 10, textAlign: 'right', fontFamily: "'JetBrains Mono', monospace", fontSize: 9, color: 'var(--color-text-3)' }}>
                Record assembled {new Date(generatedAt).toLocaleString()}
              </p>}
            </section>
            </>}
          </motion.div>
        )}

        {!isEmbedded && <div
          style={{
            marginTop: 48,
            borderRadius: 16,
            border: '1px solid var(--color-border)',
            background: 'var(--color-surface)',
            padding: 24,
          }}
        >
          <h2 style={{ fontFamily: "'Inter', sans-serif", fontSize: 22, fontWeight: 800, margin: 0 }}>
            Want to do both?
          </h2>
          <p style={{ fontFamily: "'Inter', sans-serif", fontSize: 14, lineHeight: 1.6, color: 'var(--color-text-2)', margin: '8px 0 0' }}>
            You can also check what is on your ballot and find where to vote.
          </p>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 12, marginTop: 18 }}>
            <Link to="/act#act-option-vote" style={{ display: 'inline-flex', minHeight: 44, alignItems: 'center', justifyContent: 'center', borderRadius: 10, background: '#dda91f', color: '#0f172a', fontFamily: "'Inter', sans-serif", fontSize: 14, fontWeight: 800, padding: '0 18px', textDecoration: 'none' }}>
              Plan my vote
            </Link>
            <Link to="/act" style={{ display: 'inline-flex', minHeight: 44, alignItems: 'center', justifyContent: 'center', borderRadius: 10, border: '1px solid var(--color-border)', color: 'var(--color-text-1)', fontFamily: "'Inter', sans-serif", fontSize: 14, fontWeight: 700, padding: '0 18px', textDecoration: 'none' }}>
              Back to ACT choices
            </Link>
          </div>
        </div>}

        {/* Footer */}
        {!isEmbedded && <div
          style={{
            marginTop: 64,
            borderTop: '1px solid var(--color-border)',
            paddingTop: 20,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
          }}
        >
          <Link
            to="/politics"
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: 6,
              fontFamily: "'Inter', sans-serif",
              fontSize: 13,
              color: 'var(--color-text-2)',
              textDecoration: 'none',
            }}
            onMouseEnter={(e) => { e.currentTarget.style.color = 'var(--color-text-1)'; }}
            onMouseLeave={(e) => { e.currentTarget.style.color = 'var(--color-text-2)'; }}
          >
            <ArrowLeft size={14} /> Politics dashboard
          </Link>
          <span
            style={{
              fontFamily: "'JetBrains Mono', 'Fira Code', monospace",
              fontSize: 10,
              letterSpacing: '0.04em',
              color: 'var(--color-text-3)',
            }}
          >
            WeThePeople
          </span>
        </div>}
      </div>
    </div>
  );
}

function shortDate(value: string | null): string {
  if (!value) return 'Date unavailable';
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' });
}

type RepresentativeVote = Representative['votes'][number];
type RepresentativeBill = Representative['bills'][number];

function sentence(value: string): string {
  const trimmed = value.trim();
  if (!trimmed) return '';
  return /[.!?]$/.test(trimmed) ? trimmed : `${trimmed}.`;
}

function compactRecordText(value: string, maxLength = 110): string {
  const cleaned = value.replace(/\s+/g, ' ').trim();
  if (cleaned.length <= maxLength) return cleaned;
  const shortened = cleaned.slice(0, maxLength + 1);
  const lastWordBreak = shortened.lastIndexOf(' ');
  return `${shortened.slice(0, Math.max(lastWordBreak, Math.floor(maxLength * 0.72))).trim()}.`;
}

function humanizeRecordValue(value: string | null | undefined): string {
  const cleaned = String(value || '').trim().replace(/[_-]+/g, ' ');
  if (!cleaned) return '';
  return cleaned.charAt(0).toUpperCase() + cleaned.slice(1);
}

function normalizedRecordId(value: string | null | undefined): string {
  return String(value || '').toLowerCase().replace(/[^a-z0-9]/g, '');
}

function connectedBillForVote(rep: Representative, vote: RepresentativeVote): RepresentativeBill | null {
  const related = normalizedRecordId(vote.related_bill);
  if (!related) return null;
  return rep.bills.find((bill) => {
    const id = normalizedRecordId(bill.bill_id);
    return id.startsWith(related) || related.startsWith(id);
  }) || null;
}

function voteContextBullets(rep: Representative, vote: RepresentativeVote): string[] {
  const question = String(vote.question || '').trim();
  const normalizedQuestion = question.toLowerCase();
  const connectedBill = connectedBillForVote(rep, vote);
  const position = vote.position.toLowerCase();
  const supported = position.includes('yea') || position.includes('aye') || position === 'yes';
  const opposed = position.includes('nay') || position === 'no';
  const bullets: string[] = [];

  if (vote.bill_title) {
    bullets.push(`Subject: ${sentence(vote.bill_title)}`);
  } else if (normalizedQuestion.includes('nomination')) {
    bullets.push('This was a Senate confirmation vote on the nomination identified in the official roll call.');
  } else if (vote.related_bill) {
    bullets.push(`This roll call was connected to ${sentence(vote.related_bill)}`);
  } else if (question) {
    bullets.push(`The recorded question was ${sentence(question)}`);
  } else {
    bullets.push('This was an official congressional roll-call vote.');
  }

  if (normalizedQuestion.includes('cloture')) {
    bullets.push('A cloture vote decides whether to end debate and move toward a final decision.');
  } else if (normalizedQuestion.includes('suspend the rules')) {
    bullets.push('This expedited House procedure is used to move broadly supported measures and normally requires a two-thirds majority.');
  } else if (normalizedQuestion.includes('passage') || normalizedQuestion.includes('pass')) {
    bullets.push('This passage vote decided whether the chamber would approve the measure.');
  } else if (normalizedQuestion.includes('nomination')) {
    bullets.push('Confirmation votes determine whether a presidential nominee may take the position.');
  } else if (connectedBill?.policy_area) {
    bullets.push(`Policy area: ${sentence(connectedBill.policy_area)}`);
  }

  const positionMeaning = supported
    ? 'supporting the motion, bill, or nomination'
    : opposed
      ? 'opposing the motion, bill, or nomination'
      : `with the position recorded as ${vote.position}`;
  const result = vote.result ? ` Official outcome: ${sentence(humanizeRecordValue(vote.result))}` : '';
  bullets.push(`${rep.display_name} voted ${vote.position}, ${positionMeaning}.${result}`);

  if (connectedBill?.latest_action && bullets.length < 3) {
    bullets.push(`Latest connected action: ${sentence(humanizeRecordValue(connectedBill.latest_action))}`);
  }

  return bullets.slice(0, 3);
}

function billContextLines(bill: RepresentativeBill): string[] {
  const lines: string[] = [];
  if (bill.policy_area) lines.push(`Policy area: ${compactRecordText(bill.policy_area, 68)}`);
  if (bill.status) lines.push(`Status: ${compactRecordText(humanizeRecordValue(bill.status), 68)}`);
  if (bill.latest_action) {
    const action = compactRecordText(humanizeRecordValue(bill.latest_action), 105);
    lines.push(`Latest: ${action}${bill.latest_action_date ? ` � ${shortDate(bill.latest_action_date)}` : ''}`);
  }
  return lines.slice(0, 3);
}

function statusTone(value: string | null | undefined): { background: string; color: string } {
  const normalized = String(value || '').toLowerCase();
  if (/signed|passed|agreed|confirmed|enacted/.test(normalized)) return { background: '#123d30', color: '#72f0bd' };
  if (/failed|rejected|vetoed|withdrawn/.test(normalized)) return { background: '#4a2028', color: '#ffb8c0' };
  return { background: '#30364a', color: '#c7d2e8' };
}

function ConnectedRepresentativeRecord({
  rep,
  candidateIndex,
  candidateTotal,
  issueSlug = '',
  billContext = null,
  openLinksInNewTab = false,
}: {
  rep: Representative;
  candidateIndex: number;
  candidateTotal: number;
  issueSlug?: string;
  billContext?: BillActionContext | null;
  openLinksInNewTab?: boolean;
}) {
  const [visibleVoteCount, setVisibleVoteCount] = useState(3);
  const recordText = { body: '#e1e7ef', muted: '#b5bfcc', label: '#c8d1dd', link: '#c6d9f2' };
  const panels = {
    shell: { borderRadius: 14, border: '1px solid #303845', background: '#141820', padding: 'clamp(12px, 4vw, 18px)' } as React.CSSProperties,
    label: { fontFamily: "'JetBrains Mono', monospace", fontSize: 12, fontWeight: 700, letterSpacing: '.11em', textTransform: 'uppercase' as const, color: recordText.label },
  };
  const officeLabel = chamberLabel(rep.chamber) === 'Senate' ? 'U.S. Senate' : 'U.S. House';
  const locationLabel = `${rep.state}${rep.district ? ` � District ${rep.district}` : ''}`;
  const committeeSummary = rep.committees.length
    ? rep.committees.slice(0, 2).map((committee) => committee.committee_name).join(' � ')
    : 'No committee assignments are connected to this public record yet.';
  return <article aria-label={`Candidate ${candidateIndex} of ${candidateTotal}: ${rep.display_name}`} style={{ minWidth: 0, maxWidth: '100%', borderRadius: 18, border: '1px solid #2a323e', background: '#0f1319', padding: 'clamp(12px, 4vw, 22px)', overflow: 'hidden' }}>
    <div style={{ marginBottom: 18, display: 'flex', alignItems: 'center', gap: 11, flexWrap: 'wrap' }}>
      <span style={{ display: 'inline-flex', minHeight: 30, alignItems: 'center', borderRadius: 7, background: '#facc15', color: '#231b00', padding: '0 11px', fontFamily: "'JetBrains Mono', monospace", fontSize: 12, fontWeight: 850, letterSpacing: '.08em', textTransform: 'uppercase' }}>
        Candidate {String(candidateIndex).padStart(2, '0')} of {String(candidateTotal).padStart(2, '0')}
      </span>
      <span style={{ fontFamily: "'JetBrains Mono', monospace", fontSize: 12, fontWeight: 750, letterSpacing: '.08em', color: '#aebbd1', textTransform: 'uppercase' }}>
        {officeLabel} � {locationLabel}
      </span>
      <span aria-hidden="true" style={{ height: 1, minWidth: 32, flex: 1, background: '#343d52' }} />
      <span style={{ fontFamily: "'JetBrains Mono', monospace", fontSize: 12, fontWeight: 750, letterSpacing: '.07em', color: rep.is_active ? '#72f0bd' : '#ffb8c0', textTransform: 'uppercase' }}>
        {rep.is_active ? 'Active member' : 'Former member'}
      </span>
    </div>

    <header style={{ marginBottom: 18, minWidth: 0, borderRadius: 14, background: '#171d2d', padding: 'clamp(12px, 4vw, 18px)' }}>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 18, flexWrap: 'wrap' }}>
        <div className="flex flex-col items-start gap-3 sm:flex-row sm:items-center sm:gap-[14px]" style={{ minWidth: 0, flex: '1 1 520px' }}>
          <RepresentativePortrait rep={rep} size={64} radius={10} />
          <div className="w-full sm:w-auto" style={{ minWidth: 0 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 9, flexWrap: 'wrap' }}>
              <Link to={`/politics/people/${rep.person_id}`} target={openLinksInNewTab ? '_blank' : undefined} rel={openLinksInNewTab ? 'noreferrer' : undefined} style={{ color: '#f5f7fb', textDecoration: 'none', fontFamily: "'Inter', sans-serif", fontSize: 23, lineHeight: 1.25, fontWeight: 820 }}>
                {rep.display_name}
              </Link>
              <span style={{ borderRadius: 999, background: `${partyHex(rep.party)}26`, color: partyToken(rep.party), padding: '5px 9px', fontFamily: "'Inter', sans-serif", fontSize: 12, fontWeight: 800 }}>
                {partyLabel(rep.party)}
              </span>
            </div>
            <p style={{ marginTop: 7, fontFamily: "'Inter', sans-serif", fontSize: 14, lineHeight: 1.55, color: '#c2ccdd' }}>
              {committeeSummary}
            </p>
            <div style={{ marginTop: 9, display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap', fontFamily: "'JetBrains Mono', monospace", fontSize: 12, fontWeight: 700, letterSpacing: '.04em', color: '#9fadc4', textTransform: 'uppercase' }}>
              <span>{rep.votes.length} recent votes</span>
              <span aria-hidden="true">�</span>
              <span>{rep.bills.length} connected bills</span>
              <span aria-hidden="true">�</span>
              <span>{rep.sources.length} public sources</span>
            </div>
          </div>
        </div>

        <div className="w-full sm:w-auto" style={{ display: 'flex', alignItems: 'center', gap: 9, flexWrap: 'wrap' }}>
          <RepresentativeActPanel personId={rep.person_id} displayName={rep.display_name} issueSlug={issueSlug} billContext={billContext} openLinksInNewTab={openLinksInNewTab} buttonVariant="compact" />
          <Link to={`/politics/people/${rep.person_id}`} target={openLinksInNewTab ? '_blank' : undefined} rel={openLinksInNewTab ? 'noreferrer' : undefined} className="w-full justify-center sm:w-auto"
            style={{ display: 'inline-flex', minHeight: 42, alignItems: 'center', gap: 7, borderRadius: 9, background: '#252d42', padding: '0 14px', color: '#f5f7fb', textDecoration: 'none', fontSize: 13, fontWeight: 800 }}>
            Full public record <ExternalLink size={12} />
          </Link>
        </div>
      </div>
    </header>

    <section
      aria-label={`Community forecast for ${rep.display_name}`}
      style={{ marginBottom: 14, display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 16, flexWrap: 'wrap', borderRadius: 14, border: '1px solid #3b4657', background: 'linear-gradient(120deg, #172130 0%, #171b24 60%, #211d30 100%)', padding: '16px 18px' }}
    >
      <div className="flex-col sm:flex-row" style={{ display: 'flex', alignItems: 'flex-start', gap: 13, minWidth: 0 }}>
        <span style={{ width: 40, height: 40, flexShrink: 0, display: 'grid', placeItems: 'center', borderRadius: 12, background: '#29384d', color: '#b7d1f3' }} aria-hidden="true">
          <ChartNoAxesCombined size={19} />
        </span>
        <div style={{ minWidth: 0 }}>
          <p style={{ fontFamily: "'JetBrains Mono', monospace", fontSize: 10, fontWeight: 750, letterSpacing: '.13em', textTransform: 'uppercase', color: '#a9b8cb' }}>Community forecast</p>
          <h3 style={{ marginTop: 4, fontFamily: "'Inter', sans-serif", fontSize: 18, fontWeight: 780, color: '#f4f7fb' }}>
            What do you think happens next for {rep.display_name}?
          </h3>
          {rep.promises.length ? <p style={{ marginTop: 5, fontFamily: "'Inter', sans-serif", fontSize: 13, lineHeight: 1.55, color: '#c6cfdb' }}>
            Promise to watch: <Link to={`/promises/${encodeURIComponent(rep.person_id)}/${rep.promises[0].id}`} target={openLinksInNewTab ? '_blank' : undefined} rel={openLinksInNewTab ? 'noreferrer' : undefined} style={{ color: '#d8e6f8', fontWeight: 700 }}>{rep.promises[0].title}</Link>
          </p> : <p style={{ marginTop: 5, fontFamily: "'Inter', sans-serif", fontSize: 13, lineHeight: 1.55, color: '#b8c2cf' }}>
            No sourced promise is connected yet. We won't guess.
          </p>}
        </div>
      </div>
      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
        {rep.promises.length ? <Link to={`/promises?search=${encodeURIComponent(rep.display_name)}`} target={openLinksInNewTab ? '_blank' : undefined} rel={openLinksInNewTab ? 'noreferrer' : undefined} style={{ display: 'inline-flex', minHeight: 40, alignItems: 'center', justifyContent: 'center', borderRadius: 10, border: '1px solid #6b7b90', background: '#f4f7fb', color: '#142033', padding: '0 13px', textDecoration: 'none', fontSize: 13, fontWeight: 800 }}>
          View {rep.promises.length} sourced {rep.promises.length === 1 ? 'promise' : 'promises'}
        </Link> : <span aria-label="No sourced promises available" style={{ display: 'inline-flex', minHeight: 40, alignItems: 'center', justifyContent: 'center', borderRadius: 10, border: '1px solid #3d4755', background: '#171c24', color: '#aeb8c6', padding: '0 13px', fontSize: 13, fontWeight: 700 }}>
          No promises available
        </span>}
        <Link to={rep.election_forecasts[0]?.forecast_url || `/forecasts?person_id=${encodeURIComponent(rep.person_id)}`} target={openLinksInNewTab ? '_blank' : undefined} rel={openLinksInNewTab ? 'noreferrer' : undefined} style={{ display: 'inline-flex', minHeight: 40, alignItems: 'center', justifyContent: 'center', gap: 7, borderRadius: 10, background: '#d3dbe7', color: '#111722', padding: '0 14px', textDecoration: 'none', fontSize: 13, fontWeight: 800 }}>
          What happens next? <ArrowRight size={14} />
        </Link>
      </div>
    </section>

    <div style={{ display: 'grid', gap: 18 }}>
      <section style={{ ...panels.shell, background: '#171d2d', borderColor: '#343d52' }}>
        <div style={{ display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between', gap: 14, flexWrap: 'wrap' }}>
          <div>
            <p style={{ ...panels.label, display: 'flex', alignItems: 'center', gap: 7, color: '#f4cf3f' }}><VoteIcon size={14} /> Latest votes</p>
            <p style={{ marginTop: 8, maxWidth: 760, fontSize: 15, lineHeight: 1.65, color: recordText.muted }}>
              Read the official roll call, what the vote was deciding, and how {rep.display_name}'s position affected the outcome.
            </p>
          </div>
          <span style={{ fontFamily: "'JetBrains Mono', monospace", fontSize: 12, fontWeight: 700, letterSpacing: '.08em', color: '#9aa8c0', textTransform: 'uppercase' }}>
            {rep.votes.length ? `${Math.min(rep.votes.length, visibleVoteCount)} of ${rep.votes.length} recent roll calls` : 'Awaiting records'}
          </span>
        </div>

        {rep.votes.length ? (
          <div style={{ marginTop: 16, display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 280px), 1fr))', gap: 14, alignItems: 'stretch' }}>
            {rep.votes.slice(0, visibleVoteCount).map((vote, index) => {
              const isOpposed = vote.position.toLowerCase().includes('nay') || vote.position.toLowerCase() === 'no';
              const isSupported = vote.position.toLowerCase().includes('yea') || vote.position.toLowerCase().includes('aye') || vote.position.toLowerCase() === 'yes';
              const voteTone = isOpposed
                ? { background: '#4a2028', color: '#ffc0c7', icon: 'x' }
                : isSupported
                  ? { background: '#0f4937', color: '#73f2be', icon: '�' }
                  : { background: '#343b4f', color: '#d5dbea', icon: '' };
              return <div key={`${vote.vote_date}-${index}`} style={{ minHeight: 310, display: 'flex', flexDirection: 'column', borderRadius: 14, border: '1px solid #39435a', background: '#20273a', padding: 18 }}>
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 10, flexWrap: 'wrap' }}>
                  <span style={{ display: 'inline-flex', minHeight: 34, alignItems: 'center', gap: 7, borderRadius: 7, background: voteTone.background, color: voteTone.color, padding: '0 11px', fontFamily: "'JetBrains Mono', monospace", fontSize: 13, fontWeight: 850, letterSpacing: '.06em', textTransform: 'uppercase' }}>
                    <span aria-hidden="true" style={{ fontSize: 16 }}>{voteTone.icon}</span>{vote.position}
                  </span>
                  <span style={{ fontFamily: "'JetBrains Mono', monospace", fontSize: 12, fontWeight: 700, letterSpacing: '.06em', color: '#b5c1d6', textTransform: 'uppercase' }}>{shortDate(vote.vote_date)}</span>
                </div>

                <h3 style={{ marginTop: 15, fontFamily: "'Inter', sans-serif", fontSize: 18, lineHeight: 1.35, fontWeight: 800, color: '#f5f7fb' }}>
                  {vote.bill_title || vote.question || vote.related_bill || 'Congressional roll-call vote'}
                </h3>
                {vote.related_bill && <p style={{ marginTop: 6, fontFamily: "'JetBrains Mono', monospace", fontSize: 12, fontWeight: 700, color: '#f4cf3f' }}>{vote.related_bill}</p>}

                <ul style={{ margin: '14px 0 0', paddingLeft: 21, color: '#c6d0e3' }}>
                  {voteContextBullets(rep, vote).map((item) => <li key={item} style={{ marginTop: 7, fontSize: 15, lineHeight: 1.55 }}>{item}</li>)}
                </ul>

                <div style={{ marginTop: 'auto', paddingTop: 16, borderTop: '1px solid #343d52', display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 10, flexWrap: 'wrap' }}>
                  <span style={{ fontFamily: "'JetBrains Mono', monospace", fontSize: 12, fontWeight: 800, letterSpacing: '.06em', color: statusTone(vote.result).color, textTransform: 'uppercase' }}>
                    {vote.result ? humanizeRecordValue(vote.result) : 'Result unavailable'}
                  </span>
                  {vote.source_url && <a href={vote.source_url} target="_blank" rel="noreferrer" style={{ display: 'inline-flex', alignItems: 'center', gap: 5, color: '#f4cf3f', fontSize: 13, fontWeight: 800, textDecoration: 'none' }}>Congress.gov source <ExternalLink size={12} /></a>}
                </div>
              </div>;
            })}
          </div>
        ) : <p style={{ marginTop: 14, fontSize: 15, lineHeight: 1.65, color: recordText.muted }}>No roll-call votes are available in the connected source yet.</p>}
        <div style={{ marginTop: 16, display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
          {visibleVoteCount < rep.votes.length && <button
            type="button"
            onClick={() => setVisibleVoteCount((count) => Math.min(count + 3, rep.votes.length))}
            style={{ minHeight: 42, borderRadius: 9, border: '1px solid #52617a', background: '#263149', color: '#f4f7fb', padding: '0 14px', fontSize: 13, fontWeight: 800, cursor: 'pointer' }}
          >
            Load 3 more votes
          </button>}
          <Link
            to={`/politics/people/${rep.person_id}?tab=votes`}
            target={openLinksInNewTab ? '_blank' : undefined}
            rel={openLinksInNewTab ? 'noreferrer' : undefined}
            style={{ display: 'inline-flex', minHeight: 42, alignItems: 'center', gap: 6, color: '#f4cf3f', fontSize: 13, fontWeight: 800, textDecoration: 'none' }}
          >
            View all votes for {rep.display_name} <ExternalLink size={12} />
          </Link>
        </div>
      </section>

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 280px), 1fr))', gap: 14, alignItems: 'stretch' }}>
        <section style={{ ...panels.shell, minHeight: 330, display: 'flex', flexDirection: 'column', background: '#171d2d', borderColor: '#343d52' }}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 10 }}>
            <p style={{ ...panels.label, display: 'flex', alignItems: 'center', gap: 7, color: '#f4cf3f' }}><FileText size={14} /> Bills</p>
            <span style={{ fontFamily: "'JetBrains Mono', monospace", fontSize: 12, fontWeight: 700, color: '#b5c1d6' }}>{rep.bills.length} connected</span>
          </div>

          {rep.bills.length ? <div style={{ marginTop: 14, display: 'grid', gap: 10 }}>
            {rep.bills.slice(0, 2).map((bill) => {
              const tone = statusTone(bill.status || bill.latest_action);
              return <div key={`${bill.bill_id}-${bill.role}`} style={{ borderRadius: 11, background: '#232b40', padding: 13 }}>
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8, flexWrap: 'wrap' }}>
                  <span style={{ fontFamily: "'JetBrains Mono', monospace", fontSize: 12, fontWeight: 850, letterSpacing: '.06em', color: '#f4cf3f', textTransform: 'uppercase' }}>{bill.bill_id}</span>
                  <span style={{ borderRadius: 6, background: tone.background, color: tone.color, padding: '4px 7px', fontFamily: "'JetBrains Mono', monospace", fontSize: 11, fontWeight: 800, letterSpacing: '.04em', textTransform: 'uppercase' }}>{humanizeRecordValue(bill.status || bill.latest_action || bill.role)}</span>
                </div>
                <a
                  href={bill.source_url}
                  target="_blank"
                  rel="noreferrer"
                  title={bill.title}
                  style={{ marginTop: 8, display: '-webkit-box', WebkitBoxOrient: 'vertical', WebkitLineClamp: 3, overflow: 'hidden', color: '#f5f7fb', fontSize: 15, fontWeight: 750, lineHeight: 1.45, textDecoration: 'none' }}
                >
                  {bill.title}
                </a>
                <ul style={{ margin: '9px 0 0', paddingLeft: 18, color: '#b7c2d7' }}>
                  {billContextLines(bill).map((line) => <li key={line} style={{ marginTop: 5, fontSize: 13, lineHeight: 1.45 }}>{line}</li>)}
                </ul>
              </div>;
            })}
          </div> : <p style={{ marginTop: 14, fontSize: 15, lineHeight: 1.65, color: recordText.muted }}>No sponsored or cosponsored bills are available in the connected source yet.</p>}

          <Link to={`/politics/people/${rep.person_id}`} target={openLinksInNewTab ? '_blank' : undefined} rel={openLinksInNewTab ? 'noreferrer' : undefined} style={{ marginTop: 'auto', paddingTop: 16, display: 'inline-flex', alignItems: 'center', gap: 5, color: '#f4cf3f', fontSize: 13, fontWeight: 800, textDecoration: 'none' }}>
            View all connected bills <ExternalLink size={12} />
          </Link>
        </section>

        <section style={{ ...panels.shell, minHeight: 330, display: 'flex', flexDirection: 'column', background: '#171d2d', borderColor: '#343d52' }}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 10 }}>
            <p style={{ ...panels.label, display: 'flex', alignItems: 'center', gap: 7, color: '#f4cf3f' }}><ChartNoAxesCombined size={14} /> Next-election outlook</p>
            <span style={{ fontFamily: "'JetBrains Mono', monospace", fontSize: 12, fontWeight: 700, color: '#b5c1d6' }}>{rep.election_forecasts[0]?.closes_at ? shortDate(rep.election_forecasts[0].closes_at) : 'No market yet'}</span>
          </div>

          {rep.election_forecasts.length ? rep.election_forecasts.slice(0, 1).map((forecast) => <div key={forecast.id} style={{ marginTop: 15, display: 'flex', minHeight: 240, flexDirection: 'column' }}>
            <div style={{ display: 'grid', gap: 9 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', gap: 12, borderBottom: '1px solid #30394d', paddingBottom: 9 }}>
                <span style={{ fontSize: 13, color: '#aebbd1' }}>Forecast question</span>
                <strong style={{ maxWidth: '65%', textAlign: 'right', fontSize: 14, lineHeight: 1.45, color: '#f5f7fb' }}>{forecast.question}</strong>
              </div>
              <div style={{ display: 'flex', justifyContent: 'space-between', gap: 12, borderBottom: '1px solid #30394d', paddingBottom: 9 }}>
                <span style={{ fontSize: 13, color: '#aebbd1' }}>Tracked candidate</span>
                <strong style={{ textAlign: 'right', fontSize: 14, color: '#f5f7fb' }}>{forecast.candidate_option?.label || rep.display_name}</strong>
              </div>
            </div>
            <p style={{ marginTop: 14, fontSize: 14, lineHeight: 1.65, color: '#c2ccdd' }}>This verified civic forecast lets people record what they think will happen, then compare the crowd's expectations as the election approaches.</p>
            <Link to={forecast.forecast_url} target={openLinksInNewTab ? '_blank' : undefined} rel={openLinksInNewTab ? 'noreferrer' : undefined} style={{ marginTop: 'auto', paddingTop: 15, display: 'inline-flex', alignItems: 'center', gap: 5, color: '#f4cf3f', fontSize: 13, fontWeight: 800, textDecoration: 'none' }}>Open forecast <ExternalLink size={12} /></Link>
          </div>) : <div style={{ marginTop: 15, display: 'flex', minHeight: 240, flexDirection: 'column' }}>
            <div style={{ display: 'grid', gap: 9 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', gap: 12, borderBottom: '1px solid #30394d', paddingBottom: 9 }}>
                <span style={{ fontSize: 13, color: '#aebbd1' }}>Contest market</span>
                <strong style={{ textAlign: 'right', fontSize: 14, color: '#f5f7fb' }}>Not yet published</strong>
              </div>
              <div style={{ display: 'flex', justifyContent: 'space-between', gap: 12, borderBottom: '1px solid #30394d', paddingBottom: 9 }}>
                <span style={{ fontSize: 13, color: '#aebbd1' }}>Connection</span>
                <strong style={{ textAlign: 'right', fontSize: 14, color: '#72f0bd' }}>Automatic when verified</strong>
              </div>
            </div>
            <p style={{ marginTop: 14, fontSize: 14, lineHeight: 1.65, color: '#c2ccdd' }}>No sourced forecast is published for {rep.display_name}'s next election yet. ACT will connect it here when a verified contest becomes available.</p>
            <Link to="/forecasts" target={openLinksInNewTab ? '_blank' : undefined} rel={openLinksInNewTab ? 'noreferrer' : undefined} style={{ marginTop: 'auto', paddingTop: 15, display: 'inline-flex', alignItems: 'center', gap: 5, color: '#f4cf3f', fontSize: 13, fontWeight: 800, textDecoration: 'none' }}>Browse all forecasts <ExternalLink size={12} /></Link>
          </div>}
        </section>

        <section style={{ ...panels.shell, minHeight: 330, display: 'flex', flexDirection: 'column', background: '#171d2d', borderColor: '#343d52' }}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 10 }}>
            <p style={{ ...panels.label, display: 'flex', alignItems: 'center', gap: 7, color: '#f4cf3f' }}><Landmark size={14} /> Money & oversight</p>
            <span style={{ fontFamily: "'JetBrains Mono', monospace", fontSize: 12, fontWeight: 700, color: '#b5c1d6' }}>Connected records</span>
          </div>

          <div style={{ marginTop: 14, display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 9 }}>
            {[
              { label: 'Committees', value: rep.committees.length, color: '#f5f7fb' },
              { label: 'Recent trades', value: rep.trades.length, color: rep.trades.length ? '#f4cf3f' : '#72f0bd' },
              { label: 'Donor groups', value: rep.donors.length, color: rep.donors.length ? '#f4cf3f' : '#f5f7fb' },
              { label: 'Alerts', value: rep.anomalies.length, color: rep.anomalies.length ? '#ff9ca8' : '#72f0bd' },
            ].map((item) => <div key={item.label} style={{ borderRadius: 10, background: '#232b40', padding: '12px 13px' }}>
              <strong style={{ display: 'block', color: item.color, fontSize: 19, fontWeight: 850 }}>{item.value}</strong>
              <span style={{ display: 'block', marginTop: 4, fontSize: 13, lineHeight: 1.35, color: '#b7c2d7' }}>{item.label}</span>
            </div>)}
          </div>

          <ul style={{ margin: '14px 0 0', paddingLeft: 20, color: '#c2ccdd' }}>
            <li style={{ fontSize: 13, lineHeight: 1.55 }}>{rep.committees.length ? `${rep.committees.length} committee assignment${rep.committees.length === 1 ? '' : 's'} connect this member to the policy areas they help oversee.` : 'No committee assignments are connected to this record yet.'}</li>
            <li style={{ marginTop: 6, fontSize: 13, lineHeight: 1.55 }}>{rep.trades.length ? `${rep.trades.length} recent financial trade disclosure${rep.trades.length === 1 ? '' : 's'} are available for review.` : 'No recent trade disclosures appear in the connected source.'}</li>
          </ul>

          <Link to={`/politics/people/${rep.person_id}`} target={openLinksInNewTab ? '_blank' : undefined} rel={openLinksInNewTab ? 'noreferrer' : undefined} style={{ marginTop: 'auto', paddingTop: 15, display: 'inline-flex', alignItems: 'center', gap: 5, color: '#f4cf3f', fontSize: 13, fontWeight: 800, textDecoration: 'none' }}>Inspect money and oversight sources <ExternalLink size={12} /></Link>
        </section>
      </div>
    </div>
  </article>;
}

// ?? Rep Card ??

function RepCard({ rep, issueSlug, billContext = null, openLinksInNewTab = false, selected = false, onSelect }: { rep: Representative; issueSlug?: string; billContext?: BillActionContext | null; openLinksInNewTab?: boolean; selected?: boolean; onSelect: () => void }) {
  const hex = partyHex(rep.party);
  const token = partyToken(rep.party);
  const isSenate = chamberLabel(rep.chamber) === 'Senate';

  return (
    <div
      style={{
        borderRadius: 12,
        border: selected ? '1px solid #dda91f' : '1px solid var(--color-border)',
        background: selected ? '#191b20' : 'var(--color-surface)',
        padding: 20,
        transition: 'all 200ms',
      }}
      onMouseEnter={(e) => { e.currentTarget.style.borderColor = 'var(--color-border-hover)'; }}
      onMouseLeave={(e) => { e.currentTarget.style.borderColor = selected ? '#dda91f' : 'var(--color-border)'; }}
    >
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          gap: 14,
        }}
      >
          <RepresentativePortrait rep={rep} />
          <div style={{ minWidth: 0, flex: 1 }}>
            {rep.profile_available === false && rep.official_url ? <a href={rep.official_url} target="_blank" rel="noreferrer" style={{ textDecoration: 'none' }}><h3
              style={{
                fontFamily: "'Inter', sans-serif",
                fontSize: 16,
                fontWeight: 600,
                color: 'var(--color-text-1)',
                overflow: 'hidden',
                textOverflow: 'ellipsis',
                whiteSpace: 'nowrap',
              }}
            >
              {rep.display_name}
            </h3></a> : <Link to={`/politics/people/${rep.person_id}`} target={openLinksInNewTab ? '_blank' : undefined} rel={openLinksInNewTab ? 'noreferrer' : undefined} style={{ textDecoration: 'none' }}><h3
              style={{ fontFamily: "'Inter', sans-serif", fontSize: 16, fontWeight: 600, color: 'var(--color-text-1)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}
            >{rep.display_name}</h3></Link>}
            <p
              style={{
                marginTop: 2,
                fontFamily: "'JetBrains Mono', 'Fira Code', monospace",
                fontSize: 11,
                color: 'var(--color-text-3)',
              }}
            >
              {rep.state}{rep.district ? `, District ${rep.district}` : ''}
            </p>
          </div>
      </div>

        <div style={{ marginTop: 14, display: 'flex', flexWrap: 'wrap', gap: 6 }}>
          <span
            style={{
              borderRadius: 999,
              padding: '4px 10px',
              fontFamily: "'JetBrains Mono', 'Fira Code', monospace",
              fontSize: 10,
              fontWeight: 700,
              textTransform: 'uppercase',
              letterSpacing: '0.06em',
              background: `${hex}1F`,
              color: token,
            }}
          >
            {partyLabel(rep.party)}
          </span>
          <span
            style={{
              borderRadius: 999,
              background: 'var(--color-surface-2)',
              padding: '4px 10px',
              fontFamily: "'JetBrains Mono', 'Fira Code', monospace",
              fontSize: 10,
              fontWeight: 700,
              textTransform: 'uppercase',
              letterSpacing: '0.06em',
              color: 'var(--color-text-2)',
            }}
          >
            {chamberLabel(rep.chamber)}
          </span>
          {isSenate && (
            <span
              style={{
                borderRadius: 999,
                background: 'rgba(61,184,122,0.15)',
                padding: '4px 10px',
                fontFamily: "'JetBrains Mono', 'Fira Code', monospace",
                fontSize: 10,
                fontWeight: 700,
                color: 'var(--color-green)',
              }}
            >
              Your senator
            </span>
          )}
          {!rep.is_active && (
            <span
              style={{
                borderRadius: 999,
                background: 'rgba(230,57,70,0.12)',
                padding: '3px 10px',
                fontFamily: "'JetBrains Mono', 'Fira Code', monospace",
                fontSize: 10,
                color: 'var(--color-red)',
              }}
            >
              Inactive
            </span>
          )}
        </div>

        <button
          type="button"
          onClick={onSelect}
          aria-pressed={selected}
          style={{
            marginTop: 14,
            width: '100%',
            minHeight: 44,
            borderRadius: 10,
            border: selected ? '1px solid #dda91f' : '1px solid var(--color-border)',
            background: selected ? '#dda91f' : '#1b2028',
            color: selected ? '#111722' : 'var(--color-text-1)',
            fontSize: 13,
            fontWeight: 800,
            cursor: 'pointer',
          }}
        >
          {selected ? 'Viewing below - jump to record' : `Review ${rep.display_name}`}
        </button>

        <RepresentativeActPanel personId={rep.person_id} displayName={rep.display_name} issueSlug={issueSlug} billContext={billContext} openLinksInNewTab={openLinksInNewTab} />

        {/* Contribute to campaign */}
        <a
          href={(() => {
            const q = encodeURIComponent(rep.display_name);
            const p = rep.party?.charAt(0);
            if (p === 'D') return `https://secure.actblue.com/search?q=${q}`;
            if (p === 'R') return `https://secure.winred.com/search?query=${q}`;
            return `https://www.fec.gov/data/candidates/?search=${q}`;
          })()}
          target="_blank"
          rel="noopener noreferrer"
          onClick={(e) => e.stopPropagation()}
          style={{
            marginTop: 14,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            gap: 6,
            borderRadius: 10,
            padding: '9px 12px',
            fontFamily: "'Inter', sans-serif",
            fontSize: 12,
            fontWeight: 600,
            background: 'rgba(255,255,255,.025)',
            color: 'var(--color-text-2)',
            border: '1px solid var(--color-border)',
            textDecoration: 'none',
            transition: 'background 150ms',
          }}
          onMouseEnter={(e) => { e.currentTarget.style.background = 'rgba(255,255,255,.055)'; }}
          onMouseLeave={(e) => { e.currentTarget.style.background = 'rgba(255,255,255,.025)'; }}
        >
          <Heart size={13} /> Contribute to campaign
        </a>
    </div>
  );
}


