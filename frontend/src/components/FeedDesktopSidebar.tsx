import {
  Activity,
  ArrowLeftRight,
  BadgeCheck,
  BarChart3,
  BriefcaseBusiness,
  Building2,
  FileText,
  Gauge,
  Landmark,
  Layers3,
  LayoutList,
  Mail,
  MapPin,
  Megaphone,
  Network,
  Scale,
  ScrollText,
  ShieldCheck,
  Users,
} from 'lucide-react';
import { Link, useLocation } from 'react-router-dom';

import { POLITICS_LINKS, type NavLink } from './SectorHeader';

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
  Messages: Mail,
  Institutions: Building2,
  Companies: Building2,
  Lobbying: Megaphone,
  Contracts: FileText,
  Enforcement: ShieldCheck,
} as const;

type FeedDesktopSidebarProps = {
  sector?: string;
  label?: string;
  links?: NavLink[];
  accent?: string;
};

export default function FeedDesktopSidebar({
  sector = 'politics',
  label = 'Politics',
  links = POLITICS_LINKS,
  accent = '#F5B800',
}: FeedDesktopSidebarProps) {
  const { pathname } = useLocation();
  const sidebarLinks = links.some((item) => item.to === '/messages')
    ? links
    : [...links, { label: 'Messages', to: '/messages' }];
  const dashboardPath = links.find((item) => item.label === 'Dashboard')?.to;
  const entityLink = links.find((item) => item.label === 'Institutions' || item.label === 'Companies');
  const matchesNamedSection = links.some((item) =>
    item.label !== 'Dashboard' &&
    (pathname === item.to || pathname === `${item.to}/` || pathname.startsWith(`${item.to}/`)),
  );
  const entityDetailActive = Boolean(
    dashboardPath &&
    entityLink &&
    !matchesNamedSection &&
    new RegExp(`^${dashboardPath.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}/[^/]+/?$`).test(pathname),
  );

  return (
    <aside
      className="relative z-20 hidden border-r border-white/[.06] bg-[#0D131F] py-2 pr-2 xl:block"
      aria-label={`${label} navigation`}
      data-testid="sector-desktop-sidebar"
      data-sector={sector}
    >
      <div className="sticky top-[60px] max-h-[calc(100vh-68px)] overflow-y-auto pr-0.5 [scrollbar-width:thin]">
        <div className="mb-1.5 px-2.5 font-mono text-[9px] font-bold uppercase tracking-[0.14em] text-[#64748B]">
          {label}
        </div>
        <nav className="space-y-0.5" aria-label={`${label} menu`}>
          {sidebarLinks.map((item) => {
            const Icon = ICONS[item.label as keyof typeof ICONS] ?? LayoutList;
            const to = item.label === 'Feed' ? '/' : item.to;
            const active = item === entityLink && entityDetailActive
              ? true
              : item.label === 'Agenda' && pathname.startsWith('/issues/')
                ? true
                : to === '/' || item.label === 'Dashboard'
                  ? pathname === to || pathname === `${to}/`
                  : pathname === to || pathname === `${to}/` || pathname.startsWith(`${to}/`);
            return (
              <Link
                key={item.label}
                to={to}
                aria-current={active ? 'page' : undefined}
                className={`group flex h-9 items-center gap-2.5 rounded-md px-2.5 text-[12.5px] leading-none no-underline transition-colors focus-visible:outline-none focus-visible:ring-2 ${
                  active
                    ? 'font-bold'
                    : 'font-medium text-[#94A3B8] hover:bg-white/[.05] hover:text-[#F1F5F9]'
                }`}
                style={active ? { backgroundColor: `${accent}26`, color: accent } : undefined}
              >
                <Icon className="h-[15px] w-[15px] shrink-0" aria-hidden="true" />
                <span>{item.label}</span>
              </Link>
            );
          })}
        </nav>
      </div>
    </aside>
  );
}

