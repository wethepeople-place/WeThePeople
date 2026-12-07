import { BarChart3, BriefcaseBusiness, Landmark, LayoutList, ScrollText, Users } from 'lucide-react';
import { useEffect, useState } from 'react';
import { NavLink, useLocation } from 'react-router-dom';

const desktop = [
  { label: 'Feed', to: '/videos' },
  { label: 'Agenda', to: '/agenda' },
  { label: 'Jobs', to: '/jobs' },
  { label: 'ACT', to: '/act' },
  { label: 'Reps', to: '/politics/find-rep' },
  { label: 'Laws', to: '/politics/legislation' },
  { label: 'Forecasts', to: '/forecasts' },
] as const;

const desktopIcons = { Feed: LayoutList, Agenda: ScrollText, Jobs: BriefcaseBusiness, ACT: Landmark, Reps: Users, Laws: ScrollText, Forecasts: BarChart3 } as const;

const navLink = 'flex min-h-14 min-w-0 flex-col items-center justify-center gap-1 rounded-xl px-1 text-[9px] font-semibold text-[#9ba6b8] outline-none transition hover:bg-white/[.08] hover:text-white focus-visible:ring-2 focus-visible:ring-[#0A84FF] sm:text-[10px]';

const MOBILE_QUERY = '(max-width: 767px)';
const TOP_REVEAL_POINT = 12;
const DIRECTION_THRESHOLD = 10;

export default function CivicJourneyNav() {
  const location = useLocation();
  const [mobileNavHidden, setMobileNavHidden] = useState(false);

  useEffect(() => {
    const query = window.matchMedia?.(MOBILE_QUERY);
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

  useEffect(() => {
    const media = window.matchMedia?.(MOBILE_QUERY);
    if (!media) return;

    let lastY = Math.max(window.scrollY, 0);
    let direction = 0;
    let directionalDistance = 0;
    let ticking = false;

    const reset = () => {
      setMobileNavHidden(false);
      lastY = Math.max(window.scrollY, 0);
      direction = 0;
      directionalDistance = 0;
    };

    const update = () => {
      ticking = false;
      if (!media.matches) {
        reset();
        return;
      }

      const nextY = Math.max(window.scrollY, 0);
      const delta = nextY - lastY;

      if (nextY <= TOP_REVEAL_POINT) {
        setMobileNavHidden(false);
        direction = 0;
        directionalDistance = 0;
      } else if (delta !== 0) {
        // A positive delta means the reader swiped upward and the page content
        // is moving up. Accumulate small touch-scroll events to prevent jitter.
        const nextDirection = delta > 0 ? 1 : -1;
        if (nextDirection !== direction) {
          direction = nextDirection;
          directionalDistance = 0;
        }
        directionalDistance += Math.abs(delta);

        if (directionalDistance >= DIRECTION_THRESHOLD) {
          setMobileNavHidden(nextDirection > 0);
          directionalDistance = 0;
        }
      }

      lastY = nextY;
    };

    const onScroll = () => {
      if (ticking) return;
      ticking = true;
      window.requestAnimationFrame(update);
    };

    window.addEventListener('scroll', onScroll, { passive: true });
    media.addEventListener?.('change', reset);
    reset();

    return () => {
      window.removeEventListener('scroll', onScroll);
      media.removeEventListener?.('change', reset);
      setMobileNavHidden(false);
    };
  }, [location.pathname]);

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

    <nav
      aria-label="Primary"
      aria-hidden={mobileNavHidden}
      inert={mobileNavHidden}
      data-hidden={mobileNavHidden ? 'true' : 'false'}
      className={`fixed inset-x-2 bottom-2 z-[70] rounded-[1.2rem] border border-white/10 bg-[#070b12]/92 px-1 pb-[max(.15rem,env(safe-area-inset-bottom))] pt-1 text-[#9ba6b8] shadow-[0_18px_50px_rgba(0,0,0,.5)] backdrop-blur-2xl transition-[transform,opacity] duration-200 ease-out motion-reduce:transition-none md:hidden ${mobileNavHidden ? 'pointer-events-none translate-y-[120%] opacity-0' : 'translate-y-0 opacity-100'}`}
    >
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

