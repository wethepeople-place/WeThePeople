import { BarChart3, BriefcaseBusiness, Landmark, LayoutList, Menu, ScrollText, Users, X } from 'lucide-react';
import { useEffect } from 'react';
import { NavLink } from 'react-router-dom';

const desktop = [
  { label: 'Feed', to: '/videos' },
  { label: 'Agenda', to: '/agenda' },
  { label: 'Jobs', to: 'https://research.wethepeople.place/gov-salaries', external: true },
  { label: 'ACT', to: '/act' },
  { label: 'Reps', to: '/politics/find-rep' },
  { label: 'Laws', to: '/politics/legislation' },
  { label: 'Forecasts', to: '/forecasts' },
] as const;

const desktopIcons = { Feed: LayoutList, Agenda: ScrollText, Jobs: BriefcaseBusiness, ACT: Landmark, Reps: Users, Laws: ScrollText, Forecasts: BarChart3 } as const;

const mobile = [
  { label: 'Feed', to: '/videos', Icon: LayoutList },
  { label: 'Agenda', to: '/agenda', Icon: ScrollText },
  { label: 'ACT', to: '/act', Icon: Landmark },
  { label: 'Reps', to: '/politics/find-rep', Icon: Users },
] as const;

const more = [
  { label: 'Jobs', to: 'https://research.wethepeople.place/gov-salaries', Icon: BriefcaseBusiness, external: true },
  { label: 'Laws', to: '/politics/legislation', Icon: ScrollText },
  { label: 'Forecasts', to: '/forecasts', Icon: BarChart3 },
] as const;

const desktopLink = 'flex min-h-14 min-w-0 flex-col items-center justify-center gap-1 rounded-lg px-2 text-[10px] font-semibold text-[#94A3B8] outline-none hover:bg-[#1D2433] hover:text-[#F1F5F9] focus-visible:ring-2 focus-visible:ring-[#38BDF8]';
const mobileLink = 'flex min-h-14 min-w-0 flex-col items-center justify-center gap-1 rounded-lg px-1 text-[10px] font-semibold outline-none focus-visible:ring-2 focus-visible:ring-[#38BDF8]';

export default function CivicJourneyNav() {
  useEffect(() => {
    const query = window.matchMedia?.('(max-width: 767px)');
    if (!query) return;
    const previousPadding = document.body.style.paddingBottom;
    const updatePadding = () => { document.body.style.paddingBottom = query.matches ? '68px' : '88px'; };
    updatePadding();
    query.addEventListener?.('change', updatePadding);
    return () => {
      query.removeEventListener?.('change', updatePadding);
      document.body.style.paddingBottom = previousPadding;
    };
  }, []);

  return <>
    <nav aria-label="Civic journey" className="fixed bottom-3 left-1/2 z-[70] hidden w-[min(920px,calc(100%-2rem))] -translate-x-1/2 rounded-xl border border-[#263042] bg-[#080E1A]/95 px-2 py-1 text-[#94A3B8] shadow-[0_12px_36px_rgba(0,0,0,.48)] backdrop-blur md:block">
      <div className="grid grid-cols-7 gap-1">
        {desktop.map((item) => {
          const Icon = desktopIcons[item.label];
          const content = <><Icon className="h-[18px] w-[18px]" aria-hidden="true" /><span>{item.label}</span></>;
          return 'external' in item && item.external
            ? <a key={item.label} href={item.to} className={desktopLink}>{content}</a>
            : <NavLink key={item.label} to={item.to} className={({ isActive }) => `${desktopLink} ${isActive ? 'bg-[#F5B800]/15 text-[#F5B800]' : ''}`}>{content}</NavLink>;
        })}
      </div>
    </nav>

    <NavLink to="/videos?compose=1" aria-label="Create a civic post" className="fixed right-3 top-2 z-[61] inline-flex min-h-9 items-center rounded-lg bg-[#F5B800] px-4 text-xs font-bold text-[#080E1A] shadow-lg outline-none hover:bg-[#FFCA28] focus-visible:ring-2 focus-visible:ring-[#38BDF8] md:hidden">+ Post</NavLink>

    <nav aria-label="Primary" className="fixed inset-x-0 bottom-0 z-[70] border-t border-[#263042] bg-[#080E1A]/95 px-2 pb-[max(.25rem,env(safe-area-inset-bottom))] pt-1 text-[#94A3B8] shadow-[0_-8px_24px_rgba(0,0,0,.32)] backdrop-blur md:hidden">
      <div className="mx-auto grid max-w-xl grid-cols-5 gap-1">
        {mobile.map((item) => <NavLink key={item.label} to={item.to} className={({ isActive }) => `${mobileLink} ${isActive ? 'text-[#F5B800]' : 'hover:bg-[#161C28] hover:text-[#F1F5F9]'}`}><item.Icon className="h-[18px] w-[18px]" aria-hidden="true" /><span>{item.label}</span></NavLink>)}
        <details className="group relative">
          <summary className={`${mobileLink} cursor-pointer list-none hover:bg-[#161C28] hover:text-[#F1F5F9]`}><Menu className="h-[18px] w-[18px] group-open:hidden" aria-hidden="true" /><X className="hidden h-[18px] w-[18px] group-open:block" aria-hidden="true" /><span>More</span></summary>
          <div className="absolute bottom-[calc(100%+.65rem)] right-0 w-48 rounded-xl border border-[#263042] bg-[#161C28] p-2 shadow-2xl shadow-black/60">
            {more.map((item) => {
              const content = <><item.Icon className="h-4 w-4" aria-hidden="true" />{item.label}</>;
              const className = 'flex min-h-11 items-center gap-3 rounded-lg px-3 text-sm font-semibold text-[#DDE2F4] hover:bg-[#242D3F]';
              return 'external' in item && item.external ? <a key={item.label} href={item.to} className={className}>{content}</a> : <NavLink key={item.label} to={item.to} className={className}>{content}</NavLink>;
            })}
          </div>
        </details>
      </div>
    </nav>
  </>;
}

