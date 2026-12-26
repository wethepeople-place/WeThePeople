import { BrainCircuit, LayoutList, Mail, ScrollText, SquarePen, UserRound } from 'lucide-react';
import { useEffect, useState } from 'react';
import { NavLink, useLocation } from 'react-router-dom';
import { openChatAgent } from './chatAgentBus';

const mobileItems = [
  { label: 'Feed', to: '/', icon: LayoutList, primary: false },
  { label: 'Agenda', to: '/agenda', icon: ScrollText, primary: false },
  { label: 'Post', to: '/?compose=1', icon: SquarePen, primary: true },
  { label: 'AI', icon: BrainCircuit, primary: false, action: openChatAgent },
  { label: 'Messages', to: '/messages', icon: Mail, primary: false },
  { label: 'Profile', to: '/account', icon: UserRound, primary: false },
] as const;

const navLink = 'flex min-h-16 min-w-0 touch-manipulation select-none flex-col items-center justify-center gap-1 rounded-xl px-1 text-[10px] font-semibold text-[var(--color-text-2)] outline-none transition hover:bg-white/[.08] hover:text-[var(--color-text-1)] focus-visible:ring-2 focus-visible:ring-[var(--color-accent)]';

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
    const updatePadding = () => { document.body.style.paddingBottom = query.matches ? 'calc(80px + env(safe-area-inset-bottom, 0px))' : previousPadding; };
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
    <nav
      aria-label="Primary"
      aria-hidden={mobileNavHidden}
      inert={mobileNavHidden}
      data-hidden={mobileNavHidden ? 'true' : 'false'}
      className={`fixed inset-x-2 bottom-2 z-[70] rounded-[1.2rem] border border-white/10 bg-[#070b12]/92 px-1 pb-[max(.15rem,env(safe-area-inset-bottom))] pt-1 text-[#9ba6b8] shadow-[0_18px_50px_rgba(0,0,0,.5)] backdrop-blur-2xl transition-[transform,opacity] duration-200 ease-out motion-reduce:transition-none md:hidden ${mobileNavHidden ? 'pointer-events-none translate-y-[120%] opacity-0' : 'translate-y-0 opacity-100'}`}
    >
      <div className="mx-auto grid max-w-xl grid-cols-6 gap-1">
        {mobileItems.map((item) => {
          const Icon = item.icon;
          const content = <><Icon className="h-[17px] w-[17px]" aria-hidden="true" /><span>{item.label}</span></>;
          if ('action' in item) {
            return <button
              key={item.label}
              type="button"
              onClick={item.action}
              aria-label="Open AI BRAIN"
              title="AI BRAIN"
              className={navLink}
            >{content}</button>;
          }
          const composeOpen = new URLSearchParams(location.search).get('compose') === '1';
          const active = (item.label === 'Agenda' && location.pathname.startsWith('/issues/'))
            || (item.label === 'Post' && location.pathname === '/' && composeOpen);
          return <NavLink
            key={item.label}
            to={item.to}
            end={item.label === 'Feed'}
            className={({ isActive }) => {
              const selected = item.label === 'Post'
                ? active
                : active || (isActive && !(item.label === 'Feed' && composeOpen));
              if (item.primary) return `${navLink} border-2 border-[#F5B800] text-[#F5B800] hover:bg-[#F5B800]/10 hover:text-[#FFD13D] focus-visible:ring-[#F5B800] ${selected ? 'bg-[#F5B800]/[.08] shadow-[inset_0_0_0_1px_rgba(245,184,0,.18),0_5px_16px_rgba(245,184,0,.12)]' : ''}`;
              return `${navLink} ${selected ? 'border-2 border-[#0A84FF] bg-[#0A84FF]/[.07] text-[#63B3FF] shadow-[inset_0_0_0_1px_rgba(10,132,255,.15),0_5px_16px_rgba(10,132,255,.12)] hover:bg-[#0A84FF]/[.12] hover:text-[#8EC5FF]' : ''}`;
            }}
          >{content}</NavLink>;
        })}
      </div>
    </nav>
  </>;
}


