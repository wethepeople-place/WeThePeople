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
};

export default function FeedTypePicker({ currentType, onHideType }: { currentType: Exclude<GovernmentFeedType, 'all'>; onHideType?: (type: Exclude<GovernmentFeedType, 'all'>) => void }) {
  const location = useLocation();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);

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
    navigate({ pathname: '/videos', search: params.toString() ? `?${params}` : '' });
  };

  return <div ref={root} className="relative z-30 inline-flex">
    <button
      ref={trigger}
      type="button"
      aria-label={`Choose feed type from ${labels[currentType]}`}
      aria-haspopup="listbox"
      aria-expanded={open}
      onClick={() => setOpen((value) => !value)}
      className="inline-flex min-h-9 items-center gap-2 text-left text-[11px] font-bold uppercase tracking-[0.08em] text-[#F5B800] outline-none hover:text-[#FFCA28] focus-visible:ring-2 focus-visible:ring-[#38BDF8]"
    >
      <span>{labels[currentType]}</span><ChevronDown className={`h-3.5 w-3.5 transition-transform ${open ? 'rotate-180' : ''}`} />
    </button>
    {open && <div role="listbox" aria-label="Feed types" className="absolute left-0 top-full z-[70] mt-1 w-48 rounded-lg border border-[#334155] bg-[#080E1A] p-1.5 text-sm normal-case tracking-normal text-[#DDE2F4] shadow-2xl">
      {(['all', 'legislation', 'votes', 'money', 'forecasts', 'promises', 'petitions', 'accountability'] as GovernmentFeedType[]).map((type) => <button key={type} type="button" role="option" aria-selected={false} onClick={() => choose(type)} className="flex min-h-10 w-full items-center rounded-md px-3 text-left font-semibold hover:bg-[#1D2433] focus:bg-[#1D2433] focus:outline-none">{labels[type]}</button>)}
      {onHideType && <button type="button" onClick={() => { setOpen(false); onHideType(currentType); }} className="mt-1 flex min-h-10 w-full items-center border-t border-[#334155] px-3 pt-2 text-left font-semibold text-[#FCA5A5] hover:text-white focus:outline-none">Hide {labels[currentType]} from Home</button>}
    </div>}
  </div>;
}


