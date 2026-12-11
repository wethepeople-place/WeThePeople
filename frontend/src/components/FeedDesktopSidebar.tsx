import {
  Activity,
  ArrowLeftRight,
  BadgeCheck,
  BarChart3,
  BriefcaseBusiness,
  Building2,
  Gauge,
  Landmark,
  Layers3,
  LayoutList,
  MapPin,
  Megaphone,
  Network,
  Scale,
  ScrollText,
  Users,
} from 'lucide-react';
import { NavLink } from 'react-router-dom';

import { POLITICS_LINKS } from './SectorHeader';

const ICONS = {
  Sectors: Layers3,
  Dashboard: Gauge,
  Feed: LayoutList,
  Agenda: ScrollText,
  Jobs: BriefcaseBusiness,
  ACT: Megaphone,
  People: Users,
  Legislation: Landmark,
  Committees: Building2,
  Activity,
  Trades: ArrowLeftRight,
  Compare: Scale,
  'Find Rep': MapPin,
  'Influence Loops': Network,
  Forecasts: BarChart3,
  Promises: BadgeCheck,
} as const;

export default function FeedDesktopSidebar() {
  return (
    <aside
      className="relative z-20 hidden border-r border-white/[.06] bg-[#0D131F] py-4 pr-4 xl:block"
      aria-label="Politics navigation"
      data-testid="politics-desktop-sidebar"
    >
      <div className="sticky top-[68px] max-h-[calc(100vh-84px)] overflow-y-auto pr-1 [scrollbar-width:thin]">
        <div className="mb-3 px-3 font-mono text-[10px] font-bold uppercase tracking-[0.16em] text-[#64748B]">
          Politics
        </div>
        <nav className="space-y-1" aria-label="Politics menu">
          {POLITICS_LINKS.map((item) => {
            const Icon = ICONS[item.label as keyof typeof ICONS] ?? LayoutList;
            const to = item.label === 'Feed' ? '/' : item.to;
            return (
              <NavLink
                key={item.label}
                to={to}
                end={to === '/' || item.to === '/politics'}
                className={({ isActive }) => `group flex min-h-10 items-center gap-3 rounded-lg px-3 text-[13px] no-underline transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#F5B800] ${
                  isActive
                    ? 'bg-[#F5B800]/15 font-bold text-[#F5B800]'
                    : 'font-medium text-[#94A3B8] hover:bg-white/[.05] hover:text-[#F1F5F9]'
                }`}
              >
                <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                <span>{item.label}</span>
              </NavLink>
            );
          })}
        </nav>
      </div>
    </aside>
  );
}
