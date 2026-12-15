import { ChevronDown, SlidersHorizontal, X } from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';

import {
  DEFAULT_FEED_PREFERENCES,
  type FeedPreferenceKey,
  type FeedPreferences,
} from '../api/governmentFeed';

const GUEST_STORAGE_KEY = 'wtp.feed-preferences.v1';

type PreferenceOption = {
  key: FeedPreferenceKey;
  label: string;
  description?: string;
  children?: Array<{ key: FeedPreferenceKey; label: string }>;
};

const OPTIONS: PreferenceOption[] = [
  { key: 'community', label: 'Community posts', description: 'Posts and videos shared by people.' },
  { key: 'legislation', label: 'Legislation', description: 'Bills, milestones, and sponsorships.' },
  { key: 'votes', label: 'Congressional votes' },
  {
    key: 'money',
    label: 'Money & Influence',
    children: [
      { key: 'money.donations', label: 'Political donations' },
      { key: 'money.trades', label: 'Congressional trades' },
      { key: 'money.lobbying', label: 'Lobbying filings' },
      { key: 'money.contracts', label: 'Government contracts' },
      { key: 'money.enforcement', label: 'Enforcement actions' },
    ],
  },
  { key: 'forecasts', label: 'Forecasts' },
  { key: 'promises', label: 'Promise Tracker' },
  {
    key: 'accountability',
    label: 'Accountability',
    children: [
      { key: 'accountability.recalls', label: 'Product recalls' },
      { key: 'accountability.sanctions', label: 'Sanctions' },
      { key: 'accountability.sec_filings', label: 'SEC filings' },
      { key: 'accountability.emissions', label: 'Emissions reports' },
      { key: 'accountability.fara', label: 'FARA records' },
      { key: 'accountability.regulatory_comments', label: 'Regulatory comments' },
      { key: 'accountability.state_bills', label: 'State bills' },
      { key: 'accountability.anomalies', label: 'Anomalies' },
      { key: 'accountability.influence_loops', label: 'Influence loops' },
      { key: 'accountability.insider_trades', label: 'Major insider trades' },
      { key: 'accountability.fda_safety', label: 'FDA safety signals' },
      { key: 'accountability.cfpb_complaints', label: 'CFPB complaint spikes' },
      { key: 'accountability.courts', label: 'Major court events' },
    ],
  },
  { key: 'petitions', label: 'Petitions & civic actions', description: 'Ready for petition feed posts as they come online.' },
];

function normalizePreferences(value: unknown): FeedPreferences {
  if (!value || typeof value !== 'object') return DEFAULT_FEED_PREFERENCES;
  const candidate = value as Partial<FeedPreferences>;
  const hidden = Array.isArray(candidate.hidden_types)
    ? candidate.hidden_types.filter((key): key is FeedPreferenceKey => OPTIONS.some((option) => option.key === key || option.children?.some((child) => child.key === key)) || key === 'system')
    : [];
  return {
    hidden_types: Array.from(new Set(hidden)),
    community_scope: candidate.community_scope === 'following' ? 'following' : 'everyone',
  };
}

export function readGuestFeedPreferences(): FeedPreferences {
  try {
    return normalizePreferences(JSON.parse(window.localStorage.getItem(GUEST_STORAGE_KEY) || 'null'));
  } catch {
    return DEFAULT_FEED_PREFERENCES;
  }
}

export function writeGuestFeedPreferences(value: FeedPreferences): FeedPreferences {
  const normalized = normalizePreferences(value);
  window.localStorage.setItem(GUEST_STORAGE_KEY, JSON.stringify(normalized));
  return normalized;
}

function Toggle({ checked, onChange, label, disabled = false }: { checked: boolean; onChange: (checked: boolean) => void; label: string; disabled?: boolean }) {
  return <button
    type="button"
    role="switch"
    aria-checked={checked}
    aria-label={label}
    disabled={disabled}
    onClick={() => onChange(!checked)}
    className={`relative h-7 w-12 shrink-0 overflow-hidden rounded-full border p-0 transition-colors duration-200 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#F5B800] focus-visible:ring-offset-2 focus-visible:ring-offset-[#161C28] disabled:cursor-not-allowed disabled:opacity-45 ${checked ? 'border-[#F5B800] bg-[#F5B800]' : 'border-[#475569] bg-[#1D2433]'}`}
  >
    <span aria-hidden="true" className={`pointer-events-none absolute left-0.5 top-1/2 h-5 w-5 -translate-y-1/2 rounded-full bg-white shadow-sm transition-transform duration-200 ${checked ? 'translate-x-6' : 'translate-x-0'}`} />
  </button>;
}

export default function FeedPreferencesPanel({
  open,
  authenticated,
  value,
  onClose,
  onSave,
}: {
  open: boolean;
  authenticated: boolean;
  value: FeedPreferences;
  onClose: () => void;
  onSave: (value: FeedPreferences) => Promise<void>;
}) {
  const [draft, setDraft] = useState(value);
  const [expanded, setExpanded] = useState<string[]>(['money', 'accountability']);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    if (!open) return;
    setDraft(value);
    setError('');
    const close = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', close);
    return () => window.removeEventListener('keydown', close);
  }, [onClose, open, value]);

  const hidden = useMemo(() => new Set(draft.hidden_types), [draft.hidden_types]);
  if (!open) return null;

  const setEnabled = (key: FeedPreferenceKey | 'system', enabled: boolean) => {
    const next = new Set(draft.hidden_types);
    if (enabled) next.delete(key as FeedPreferenceKey);
    else next.add(key as FeedPreferenceKey);
    setDraft({ ...draft, hidden_types: Array.from(next) });
  };
  const systemEnabled = !hidden.has('system');
  const save = async () => {
    setSaving(true);
    setError('');
    try {
      await onSave(authenticated ? draft : { ...draft, community_scope: 'everyone' });
      onClose();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Your feed preferences could not be saved.');
    } finally {
      setSaving(false);
    }
  };

  return <div className="fixed inset-0 z-[100] flex items-end justify-center bg-black/70 p-0 sm:items-center sm:p-5" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>
    <section role="dialog" aria-modal="true" aria-labelledby="feed-preferences-title" className="max-h-[92vh] w-full max-w-2xl overflow-y-auto rounded-t-2xl border border-[#334155] bg-[#0D131F] p-5 text-[#F1F5F9] shadow-2xl sm:rounded-2xl sm:p-6">
      <header className="flex items-start justify-between gap-4">
        <div>
          <p className="flex items-center gap-2 text-xs font-bold uppercase tracking-[0.12em] text-[#F5B800]"><SlidersHorizontal className="h-4 w-4" />Tune my feed</p>
          <h2 id="feed-preferences-title" className="mt-2 text-2xl font-bold">Choose what you want to see</h2>
          <p className="mt-2 text-sm leading-6 text-[#94A3B8]">These choices affect only your main feed. Search, profiles, and dedicated pages stay complete.</p>
        </div>
        <button type="button" aria-label="Close feed preferences" onClick={onClose} className="grid h-11 w-11 shrink-0 place-items-center rounded-lg text-[#94A3B8] hover:bg-[#1D2433] hover:text-white"><X className="h-5 w-5" /></button>
      </header>

      <div className="mt-5 flex flex-wrap gap-2">
        <button type="button" onClick={() => setDraft(DEFAULT_FEED_PREFERENCES)} className="min-h-10 rounded-lg border border-[#475569] px-3 text-sm font-bold hover:border-[#F5B800]">Select all</button>
        <button type="button" onClick={() => setEnabled('system', false)} className="min-h-10 rounded-lg border border-[#475569] px-3 text-sm font-bold hover:border-[#F5B800]">Turn off all system posts</button>
        <button type="button" onClick={() => setDraft(DEFAULT_FEED_PREFERENCES)} className="min-h-10 rounded-lg border border-[#475569] px-3 text-sm font-bold hover:border-[#F5B800]">Reset to recommended</button>
      </div>

      <div className="mt-5 rounded-xl border border-[#263042] bg-[#161C28]">
        <div className="flex items-center justify-between gap-4 border-b border-[#263042] p-4">
          <div><p className="font-bold">All system posts</p><p className="mt-1 text-sm text-[#94A3B8]">Legislation, votes, data trackers, forecasts, promises, and accountability.</p></div>
          <Toggle checked={systemEnabled} onChange={(checked) => setEnabled('system', checked)} label="Show all system posts" />
        </div>
        {OPTIONS.map((option) => {
          const checked = !hidden.has(option.key);
          const hasChildren = Boolean(option.children?.length);
          const isExpanded = expanded.includes(option.key);
          const disabled = option.key !== 'community' && option.key !== 'petitions' && !systemEnabled;
          return <div key={option.key} className="border-b border-[#263042] last:border-0">
            <div className="flex min-h-[76px] items-center gap-3 px-4 py-3.5">
              <div className="min-w-0 flex-1">
                <p className="font-bold">{option.label}</p>
                {option.description && <p className="mt-1 text-sm text-[#94A3B8]">{option.description}</p>}
              </div>
              {hasChildren && <button type="button" aria-label={`Show ${option.label} choices`} aria-expanded={isExpanded} onClick={() => setExpanded((current) => current.includes(option.key) ? current.filter((item) => item !== option.key) : [...current, option.key])} className="grid h-10 w-10 place-items-center rounded-lg text-[#94A3B8] hover:bg-[#242D3F]"><ChevronDown className={`h-4 w-4 transition ${isExpanded ? 'rotate-180' : ''}`} /></button>}
              <Toggle checked={checked && !disabled} onChange={(next) => setEnabled(option.key, next)} label={`Show ${option.label}`} disabled={disabled} />
            </div>
            {option.key === 'community' && checked && <div className="mx-4 mb-4 rounded-lg bg-[#0D131F] p-3">
              <label htmlFor="community-scope" className="text-sm font-bold">Community posts from</label>
              <select id="community-scope" value={draft.community_scope} disabled={!authenticated} onChange={(event) => setDraft({ ...draft, community_scope: event.target.value as FeedPreferences['community_scope'] })} className="mt-2 min-h-11 w-full rounded-lg border border-[#475569] bg-[#080E1A] px-3 text-sm">
                <option value="everyone">Everyone</option>
                <option value="following">People I follow</option>
              </select>
              {!authenticated && <p className="mt-2 text-xs text-[#94A3B8]">Sign in to use the People I follow feed across your devices.</p>}
            </div>}
            {hasChildren && isExpanded && <div className="mx-4 mb-4 overflow-hidden rounded-xl border border-[#263042] bg-[#0D131F]">
              {option.children!.map((child) => <div key={child.key} className="flex min-h-14 items-center justify-between gap-4 border-b border-[#263042] px-4 py-2.5 last:border-0">
                <span className="min-w-0 pr-2 text-sm font-semibold leading-5 text-[#DDE2F4]">{child.label}</span>
                <Toggle checked={checked && !hidden.has(child.key) && !disabled} onChange={(next) => setEnabled(child.key, next)} label={`Show ${child.label}`} disabled={disabled || !checked} />
              </div>)}
            </div>}
          </div>;
        })}
      </div>

      {!authenticated && <p className="mt-4 rounded-lg border border-sky-400/25 bg-sky-400/[0.06] p-3 text-sm text-sky-100">These choices are saved on this device. Sign in to sync them across desktop and mobile.</p>}
      {error && <p role="alert" className="mt-4 text-sm font-semibold text-rose-300">{error}</p>}
      <footer className="mt-5 flex justify-end gap-3">
        <button type="button" onClick={onClose} className="min-h-11 rounded-lg border border-[#475569] px-5 font-bold">Cancel</button>
        <button type="button" disabled={saving} onClick={() => void save()} className="min-h-11 rounded-lg bg-[#F5B800] px-5 font-bold text-[#080E1A] disabled:opacity-60">{saving ? 'Saving…' : 'Save preferences'}</button>
      </footer>
    </section>
  </div>;
}

