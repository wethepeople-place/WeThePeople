import { BarChart3, BriefcaseBusiness, Landmark, LayoutList, ScrollText, Users } from 'lucide-react';
import { useEffect } from 'react';
import { NavLink, useLocation } from 'react-router-dom';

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

const navLink = 'flex min-h-14 min-w-0 flex-col items-center justify-center gap-1 rounded-xl px-1 text-[9px] font-semibold text-[#9ba6b8] outline-none transition hover:bg-white/[.08] hover:text-white focus-visible:ring-2 focus-visible:ring-[#0A84FF] sm:text-[10px]';

export default function CivicJourneyNav() {
  const location = useLocation();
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
    <nav aria-label="Civic journey" className="fixed bottom-3 left-1/2 z-[70] hidden w-[min(920px,calc(100%-2rem))] -translate-x-1/2 rounded-[1.25rem] border border-white/10 bg-[#070b12]/90 px-2 py-1.5 text-[#9ba6b8] shadow-[0_18px_55px_rgba(0,0,0,.52)] backdrop-blur-2xl md:block">
      <div className="grid grid-cols-7 gap-1">
        {desktop.map((item) => {
          const Icon = desktopIcons[item.label];
          const content = <><Icon className="h-[18px] w-[18px]" aria-hidden="true" /><span>{item.label}</span></>;
          return 'external' in item && item.external
            ? <a key={item.label} href={item.to} className={navLink}>{content}</a>
            : <NavLink key={item.label} to={item.to} className={({ isActive }) => `${navLink} ${(isActive || (item.label === 'Agenda' && location.pathname.startsWith('/issues/'))) ? 'bg-[#0A84FF]/18 text-[#63b3ff]' : ''}`}>{content}</NavLink>;
        })}
      </div>
    </nav>

    <nav aria-label="Primary" className="fixed inset-x-2 bottom-2 z-[70] rounded-[1.2rem] border border-white/10 bg-[#070b12]/92 px-1 pb-[max(.15rem,env(safe-area-inset-bottom))] pt-1 text-[#9ba6b8] shadow-[0_18px_50px_rgba(0,0,0,.5)] backdrop-blur-2xl md:hidden">
      <div className="mx-auto grid max-w-xl grid-cols-7 gap-0.5">
        {desktop.map((item) => {
          const Icon = desktopIcons[item.label];
          const active = item.label === 'Agenda' && location.pathname.startsWith('/issues/');
          const content = <><Icon className="h-[17px] w-[17px]" aria-hidden="true" /><span>{item.label}</span></>;
          return 'external' in item && item.external
            ? <a key={item.label} href={item.to} className={navLink}>{content}</a>
            : <NavLink key={item.label} to={item.to} className={({ isActive }) => `${navLink} ${(isActive || active) ? 'bg-[#0A84FF]/18 text-[#63b3ff]' : ''}`}>{content}</NavLink>;
        })}
      </div>
    </nav>
  </>;
}


