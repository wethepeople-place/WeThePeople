import { ChevronDown } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';

import type { GovernmentFeedType } from '../api/governmentFeed';

const labels: Record<GovernmentFeedType, string> = {
  all: 'All',
  legislation: 'Legislation',
  votes: 'Votes',
  money: 'Money & Influence',
  forecasts: 'Forecasts',
  promises: 'Promises',
  petitions: 'Petitions',
  accountability: 'Accountability',
  'money.donations': 'Political donations',
  'money.trades': 'Congressional trades',
  'money.lobbying': 'Lobbying filings',
  'money.contracts': 'Government contracts',
  'money.enforcement': 'Enforcement actions',
  'accountability.recalls': 'Product recalls',
  'accountability.sanctions': 'Sanctions',
  'accountability.sec_filings': 'SEC filings',
  'accountability.emissions': 'Emissions reports',
  'accountability.fara': 'FARA records',
  'accountability.regulatory_comments': 'Regulatory comments',
  'accountability.state_bills': 'State bills',
  'accountability.anomalies': 'Data anomalies',
  'accountability.influence_loops': 'Influence loops',
  'accountability.insider_trades': 'Major insider trades',
  'accountability.fda_safety': 'FDA safety alerts',
  'accountability.cfpb_complaints': 'Consumer complaint spikes',
  'accountability.courts': 'Major court events',
};

type PrimaryFeedType = 'legislation' | 'votes' | 'money' | 'forecasts' | 'promises' | 'petitions' | 'accountability';

const primaryTypes: GovernmentFeedType[] = [
  'all', 'legislation', 'votes', 'forecasts', 'promises', 'petitions',
];

const groupedTypes: Array<{ heading: string; types: GovernmentFeedType[] }> = [
  {
    heading: 'Money & Influence',
    types: ['money', 'money.donations', 'money.trades', 'money.lobbying', 'money.contracts', 'money.enforcement'],
  },
  {
    heading: 'Accountability',
    types: [
      'accountability', 'accountability.recalls', 'accountability.sanctions',
      'accountability.sec_filings', 'accountability.emissions', 'accountability.fara',
      'accountability.regulatory_comments', 'accountability.state_bills',
      'accountability.anomalies', 'accountability.influence_loops',
      'accountability.insider_trades', 'accountability.fda_safety',
      'accountability.cfpb_complaints', 'accountability.courts',
    ],
  },
];

export default function FeedTypePicker({
  currentType,
  onHideType,
}: {
  currentType: PrimaryFeedType;
  onHideType?: (type: PrimaryFeedType) => void;
}) {
  const location = useLocation();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const requested = new URLSearchParams(location.search).get('feed') as GovernmentFeedType | null;
  const selectedType = requested && requested in labels ? requested : 'all';

  useEffect(() => {
    if (!open) return;
    const closeOutside = (event: PointerEvent) => {
      if (!root.current?.contains(event.target as Node)) setOpen(false);
    };
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key !== 'Escape') return;
      setOpen(false);
      trigger.current?.focus();
    };
    document.addEventListener('pointerdown', closeOutside);
    window.addEventListener('keydown', closeOnEscape);
    return () => {
      document.removeEventListener('pointerdown', closeOutside);
      window.removeEventListener('keydown', closeOnEscape);
    };
  }, [open]);

  const choose = (type: GovernmentFeedType) => {
    const params = new URLSearchParams(location.search);
    if (type === 'all') params.delete('feed');
    else params.set('feed', type);
    params.delete('comments');
    setOpen(false);
    navigate({ pathname: '/', search: params.toString() ? `?${params}` : '' });
  };

  const option = (type: GovernmentFeedType, nested = false) => <button
    key={type}
    type="button"
    role="option"
    aria-selected={selectedType === type}
    onClick={() => choose(type)}
    className={`flex min-h-10 w-full items-center rounded-md px-3 text-left font-semibold focus:outline-none ${
      nested ? 'pl-5 text-[13px]' : ''
    } ${
      selectedType === type
        ? 'bg-[var(--color-surface-2)] text-[var(--color-text-1)]'
        : 'text-[var(--color-text-2)] hover:bg-[var(--color-surface-2)] hover:text-[var(--color-text-1)] focus:bg-[var(--color-surface-2)] focus:text-[var(--color-text-1)]'
    }`}
  >
    {type === 'money' || type === 'accountability' ? `All ${labels[type]}` : labels[type]}
  </button>;

  return <div ref={root} className="relative z-30 inline-flex min-w-0 max-w-full">
    <button
      ref={trigger}
      type="button"
      aria-label={`Choose feed type from ${labels[currentType]}`}
      aria-haspopup="listbox"
      aria-expanded={open}
      onClick={() => setOpen((value) => !value)}
      className="inline-flex min-h-9 min-w-0 max-w-full items-center gap-2 text-left text-[11px] font-bold uppercase tracking-[0.08em] text-[var(--color-text-2)] outline-none hover:text-[var(--color-text-1)] focus-visible:ring-2 focus-visible:ring-[var(--color-text-3)]"
    >
      <span className="truncate">{labels[currentType]}</span><ChevronDown className={`h-3.5 w-3.5 shrink-0 transition-transform ${open ? 'rotate-180' : ''}`} />
    </button>
    {open && <div role="listbox" aria-label="Feed types" className="absolute left-0 top-full z-[70] mt-1 max-h-[72vh] w-64 overflow-y-auto rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] p-1.5 text-sm normal-case tracking-normal text-[var(--color-text-2)] shadow-2xl">
      {primaryTypes.map((type) => option(type))}
      {groupedTypes.map((group) => <div key={group.heading} role="group" aria-label={group.heading} className="mt-1 border-t border-[var(--color-border)] pt-1">
        <p className="px-3 pb-1 pt-2 text-[10px] font-bold uppercase tracking-[0.12em] text-[var(--color-text-3)]">{group.heading}</p>
        {group.types.map((type, index) => option(type, index > 0))}
      </div>)}
      {onHideType && <button type="button" onClick={() => { setOpen(false); onHideType(currentType); }} className="mt-1 flex min-h-10 w-full items-center border-t border-[var(--color-border)] px-3 pt-2 text-left font-semibold text-[var(--color-text-2)] hover:text-[var(--color-text-1)] focus:outline-none">Hide {labels[currentType]} from Home</button>}
    </div>}
  </div>;
}
