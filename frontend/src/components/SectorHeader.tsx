import React, { useEffect, useRef, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { ChevronDown, Menu as MenuIcon, Moon, Search, Sparkles, Sun } from 'lucide-react';
import Logo from './Logo';
import { openGlobalSearch } from './searchBus';
import { SECTOR_ACCENTS } from '../lib/sectorAccents';
import { useTheme } from '../contexts/ThemeContext';
import { getSiteIdentity } from '../siteIdentity';

export interface NavLink {
  label: string;
  to: string;
}

// �� Sector switcher data ����������������������������������������������
// One row per sector that appears in the switcher dropdown. Route is the
// sector dashboard; accent is pulled from the canonical SECTOR_ACCENTS
// palette so the color dot matches each sector's header/tint everywhere
// else in the app.
interface SectorEntry {
  key: string; // matches the `sector` prop passed to <SectorHeader />
  label: string;
  route: string;
}

const SECTOR_SWITCHER: SectorEntry[] = [
  { key: 'politics',       label: 'Politics',           route: '/politics' },
  { key: 'finance',        label: 'Finance',            route: '/finance' },
  { key: 'health',         label: 'Health',             route: '/health' },
  { key: 'technology',     label: 'Technology',         route: '/technology' },
  { key: 'energy',         label: 'Energy',             route: '/energy' },
  { key: 'transportation', label: 'Transportation',     route: '/transportation' },
  { key: 'defense',        label: 'Defense',            route: '/defense' },
  { key: 'chemicals',      label: 'Chemicals',          route: '/chemicals' },
  { key: 'agriculture',    label: 'Agriculture',        route: '/agriculture' },
  { key: 'telecom',        label: 'Telecommunications', route: '/telecom' },
  { key: 'education',      label: 'Education',          route: '/education' },
];

interface SectorHeaderProps {
  sector: string;
  links: NavLink[];
  /** Accent colour override for Logo + active underline. Defaults to --color-accent. */
  accent?: string;
  /** Mark inside the Logo box. Defaults to the site's mark. */
  mark?: string;
  /** Remove the standard page gap when content provides its own sticky surface. */
  flushBottom?: boolean;
  /** At xl widths the Feed provides the politics links in its own left rail. */
  feedSidebarMode?: boolean;
  /** At xl widths the shared sector shell provides navigation in a left rail. */
  desktopSidebarMode?: boolean;
}

/**
 * Sticky sector navigation bar - redesign (Apr 2026).
 *
 * 52px bar with backdrop-blur, pinned at `top-[52px]` so it sits directly
 * under the global <EcosystemNav /> (which owns `top-0`). Left cluster is
 * the Logo + a *sector switcher button* - hover/click opens a dropdown
 * listing all 11 sectors so the user can jump from e.g. Finance  Defense
 * without a trip back to the landing grid. Right cluster is the familiar
 * underline-style nav tabs.
 *
 * Sibling sites (Verify / Research / Journal) re-skin by passing `accent`
 * + `mark`; the component itself stays sector-agnostic.
 */
function SectorHeader({
  sector,
  links,
  accent = 'var(--color-accent)',
  mark,
  flushBottom = false,
  feedSidebarMode = false,
  desktopSidebarMode = false,
}: SectorHeaderProps) {
  const { pathname } = useLocation();
  const { theme, toggleTheme } = useTheme();
  const site = getSiteIdentity();

  // �� Sector switcher dropdown state ��������������������������������
  // Open on hover (desktop) OR click (touch). A 120ms close delay on
  // mouseleave prevents the menu from snapping shut when the cursor
  // traverses the 2px gap between button and menu.
  const [open, setOpen] = useState(false);
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const closeTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const wrapperRef = useRef<HTMLDivElement>(null);
  const mobileNavRef = useRef<HTMLDivElement>(null);

  const cancelClose = () => {
    if (closeTimer.current) {
      clearTimeout(closeTimer.current);
      closeTimer.current = null;
    }
  };
  const scheduleClose = () => {
    cancelClose();
    closeTimer.current = setTimeout(() => setOpen(false), 120);
  };

  useEffect(() => {
    const handler = (e: MouseEvent) => {
      const target = e.target as Node;
      const insideMainNavigation = wrapperRef.current?.contains(target) ?? false;
      const insideSectorNavigation = mobileNavRef.current?.contains(target) ?? false;
      if (!insideMainNavigation && !insideSectorNavigation) {
        setOpen(false);
        setMobileNavOpen(false);
      }
    };
    document.addEventListener('mousedown', handler);
    return () => {
      document.removeEventListener('mousedown', handler);
      cancelClose();
    };
  }, []);

  // Close the menu on route change (otherwise it lingers after the user
  // picks a sector and the new page mounts with the menu still open).
  useEffect(() => {
    setOpen(false);
    setMobileNavOpen(false);
  }, [pathname]);

  const isLinkActive = (link: NavLink) =>
    (link.to === '/agenda' && pathname.startsWith('/issues/')) ||
    (link.to === '/'
      ? pathname === '/'
      : pathname === link.to || pathname.startsWith(link.to + '/'));

  const activeLink = [...links]
    .filter(isLinkActive)
    .sort((a, b) => b.to.length - a.to.length)[0] ?? links[0];

  return (
    <nav
      className={`wtp-sector-header sticky top-[52px] z-50 ${flushBottom && feedSidebarMode ? 'wtp-feed-header max-sm:relative max-sm:top-0' : ''} ${flushBottom ? 'mb-0' : 'mb-8'} ${feedSidebarMode || desktopSidebarMode ? 'xl:hidden' : ''} flex min-h-[52px] min-w-0 items-center justify-between overflow-visible px-2 sm:h-[52px] sm:px-8`}
      style={{
        borderBottom: '1px solid var(--color-border)',
        backgroundColor: 'var(--color-nav-bg)',
        backdropFilter: 'blur(12px)',
        WebkitBackdropFilter: 'blur(12px)',
      }}
    >
      {/* Left cluster - Logo + main navigation on mobile, sector switcher on desktop. */}
      <div
        ref={wrapperRef}
        className="relative flex min-w-0 flex-1 items-center sm:flex-none"
        style={{ gap: 12 }}
      >
        <Link
          to="/"
          className="flex items-center no-underline shrink-0"
          style={{ gap: 12 }}
          aria-label={`${site.name} home`}
        >
          <Logo size="sm" accent={accent} mark={mark ?? site.mark} wordmark={null} />
        </Link>

        <button
          type="button"
          onMouseEnter={() => {
            cancelClose();
            setOpen(true);
          }}
          onMouseLeave={scheduleClose}
          onClick={() => {
            setMobileNavOpen(false);
            setOpen((v) => !v);
          }}
          aria-label="Switch sector"
          aria-haspopup="menu"
          aria-expanded={open}
          className="hidden min-w-0 max-w-[7.25rem] items-center overflow-hidden no-underline transition-colors sm:flex sm:max-w-none sm:shrink-0"
          style={{
            gap: 6,
            padding: '6px 10px',
            background: open ? 'rgba(235,229,213,0.06)' : 'transparent',
            border: '1px solid transparent',
            borderRadius: 6,
            cursor: 'pointer',
            color: 'var(--color-text-1)',
            fontFamily: "'Inter', sans-serif",
            fontSize: 13,
            fontWeight: 600,
            letterSpacing: '0.08em',
            textTransform: 'uppercase',
          }}
        >
          <span className="truncate">{sector}</span>
          <ChevronDown
            size={12}
            style={{
              transition: 'transform 0.15s',
              transform: open ? 'rotate(180deg)' : 'rotate(0deg)',
              color: 'var(--color-text-3)',
            }}
          />
        </button>

        {/* Dropdown menu - shows all 11 sectors with their accent dot */}
        {open && (
          <div
            role="menu"
            aria-label="Switch sector"
            className="hidden sm:block"
            onMouseEnter={cancelClose}
            onMouseLeave={scheduleClose}
            style={{
              position: 'absolute',
              top: 48,
              left: 0,
              minWidth: 220,
              background: 'rgba(13, 17, 23, 0.98)',
              border: '1px solid var(--color-border)',
              borderRadius: 10,
              backdropFilter: 'blur(12px)',
              WebkitBackdropFilter: 'blur(12px)',
              padding: 6,
              boxShadow: '0 12px 32px rgba(0,0,0,0.45)',
              zIndex: 55,
            }}
          >
            <div
              style={{
                fontFamily: "'JetBrains Mono', monospace",
                fontSize: 9,
                fontWeight: 700,
                letterSpacing: '0.18em',
                textTransform: 'uppercase',
                color: 'var(--color-text-3)',
                padding: '8px 10px 6px',
              }}
            >
              Switch sector
            </div>
            {SECTOR_SWITCHER.map((entry) => {
              const isCurrent = entry.key === sector;
              const dot = SECTOR_ACCENTS[entry.key]?.accent || accent;
              return (
                <Link
                  key={entry.key}
                  to={entry.route}
                  role="menuitem"
                  onClick={() => setOpen(false)}
                  className="no-underline flex items-center transition-colors"
                  style={{
                    gap: 10,
                    padding: '8px 10px',
                    borderRadius: 6,
                    fontFamily: "'Inter', sans-serif",
                    fontSize: 13,
                    fontWeight: isCurrent ? 600 : 500,
                    color: isCurrent ? 'var(--color-text-1)' : 'var(--color-text-2)',
                    background: isCurrent ? 'rgba(235,229,213,0.06)' : 'transparent',
                  }}
                  onMouseEnter={(e) => {
                    if (!isCurrent) e.currentTarget.style.background = 'rgba(235,229,213,0.04)';
                  }}
                  onMouseLeave={(e) => {
                    if (!isCurrent) e.currentTarget.style.background = 'transparent';
                  }}
                >
                  <span
                    aria-hidden
                    style={{
                      width: 8,
                      height: 8,
                      borderRadius: '50%',
                      background: dot,
                      flexShrink: 0,
                    }}
                  />
                  <span style={{ flex: 1 }}>{entry.label}</span>
                  {isCurrent && (
                    <span
                      aria-hidden
                      style={{
                        fontSize: 9,
                        fontFamily: "'JetBrains Mono', monospace",
                        letterSpacing: '0.14em',
                        textTransform: 'uppercase',
                        color: 'var(--color-text-3)',
                      }}
                    >
                      Current
                    </span>
                  )}
                </Link>
              );
            })}
          </div>
        )}

        {/* Mobile: keep the primary site navigation beside the logo. */}
        <div className="relative min-w-0 sm:hidden">
          <button
            type="button"
            onClick={() => {
              setOpen(false);
              setMobileNavOpen((value) => !value);
            }}
            aria-haspopup="menu"
            aria-expanded={mobileNavOpen}
            aria-label="Open main navigation"
            className="flex h-9 items-center gap-1 rounded-md border border-transparent bg-transparent px-2.5 text-[13px] font-semibold uppercase tracking-[0.08em] text-[var(--color-text-1)] max-[380px]:w-9 max-[380px]:justify-center max-[380px]:px-0"
          >
            <MenuIcon aria-hidden="true" className="hidden h-4 w-4 max-[380px]:block" />
            <span className="max-[380px]:hidden">Menu</span>
            <ChevronDown
              aria-hidden="true"
              size={14}
              className={`shrink-0 transition-transform max-[380px]:hidden ${mobileNavOpen ? 'rotate-180' : ''}`}
            />
          </button>

        </div>

        {mobileNavOpen && (
          <div
            role="menu"
            aria-label="Main navigation"
            className="absolute left-0 top-11 z-[60] max-h-[min(70vh,440px)] w-[min(280px,calc(100vw-1rem))] overflow-y-auto rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-2 shadow-2xl backdrop-blur-xl sm:hidden"
          >
            <div className="px-3 pb-2 pt-1 font-mono text-[9px] font-bold uppercase tracking-[0.18em] text-[var(--color-text-3)]">
              Main menu
            </div>
            {links.map((link) => {
              const active = link === activeLink;
              return (
                <Link
                  key={link.label}
                  to={link.to}
                  role="menuitem"
                  aria-current={active ? 'page' : undefined}
                  onClick={() => setMobileNavOpen(false)}
                  className={`flex min-h-11 items-center rounded-lg px-3 text-sm no-underline transition-colors ${
                    active
                      ? 'bg-[var(--color-surface-2)] font-semibold text-[var(--color-text-1)]'
                      : 'font-medium text-[var(--color-text-2)] hover:bg-[var(--color-surface-2)] hover:text-[var(--color-text-1)]'
                  }`}
                >
                  {link.label}
                </Link>
              );
            })}
          </div>
        )}
      </div>

      {/* Mobile actions replace the hidden ecosystem row. */}
      <div className="ml-auto flex shrink-0 items-center gap-1 sm:hidden">
        <Link
          to="/agenda?quiz=1"
          aria-label="Take agenda quiz"
          title="Take agenda quiz"
          className="flex h-9 w-9 items-center justify-center rounded-lg border border-[#C5A028] bg-[#C5A028] text-[#07090C] no-underline"
        >
          <Sparkles className="h-4 w-4" aria-hidden="true" />
        </Link>
        <button
          type="button"
          onClick={openGlobalSearch}
          aria-label={`Search ${site.name}`}
          title="Search"
          className="theme-nav-control flex h-9 w-9 items-center justify-center rounded-lg border"
        >
          <Search className="h-4 w-4" aria-hidden="true" />
        </button>
        <button
          type="button"
          onClick={toggleTheme}
          aria-label={`${theme === 'light' ? 'Light' : 'Dark'} mode active. Switch to ${theme === 'dark' ? 'light' : 'dark'} mode`}
          title={`${theme === 'light' ? 'Light' : 'Dark'} mode active — switch to ${theme === 'dark' ? 'light' : 'dark'} mode`}
          className="theme-toggle"
        >
          {theme === 'light' ? <Sun aria-hidden size={17} /> : <Moon aria-hidden size={17} />}
        </button>
      </div>

      {/* Mobile: the active sector and sector switcher live on the right. */}
      <div ref={mobileNavRef} className="relative ml-1 min-w-0 sm:hidden">
        <button
          type="button"
          onClick={() => {
            setMobileNavOpen(false);
            setOpen((value) => !value);
          }}
          aria-haspopup="menu"
          aria-expanded={open}
          aria-label="Choose sector"
          className="theme-nav-control ml-auto flex h-9 max-w-[6.5rem] items-center gap-1 rounded-md border px-2.5 text-[13px] font-semibold capitalize"
        >
          <span className="truncate">{sector}</span>
          <ChevronDown
            aria-hidden="true"
            size={14}
            className={`shrink-0 transition-transform ${open ? 'rotate-180' : ''}`}
          />
        </button>

        {open && (
          <div
            role="menu"
            aria-label="Choose sector"
            className="absolute right-0 top-11 z-[60] max-h-[min(70vh,440px)] w-[min(280px,calc(100vw-2rem))] overflow-y-auto rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-2 shadow-2xl backdrop-blur-xl"
          >
            <div className="px-3 pb-2 pt-1 font-mono text-[9px] font-bold uppercase tracking-[0.18em] text-[var(--color-text-3)]">
              Switch sector
            </div>
            {SECTOR_SWITCHER.map((entry) => {
              const isCurrent = entry.key === sector;
              const dot = SECTOR_ACCENTS[entry.key]?.accent || accent;
              return (
                <Link
                  key={entry.key}
                  to={entry.route}
                  role="menuitem"
                  aria-current={isCurrent ? 'page' : undefined}
                  onClick={() => setOpen(false)}
                  className={`flex min-h-11 items-center gap-2.5 rounded-lg px-3 text-sm no-underline transition-colors ${
                    isCurrent
                      ? 'bg-[var(--color-surface-2)] font-semibold text-[var(--color-text-1)]'
                      : 'font-medium text-[var(--color-text-2)] hover:bg-[var(--color-surface-2)] hover:text-[var(--color-text-1)]'
                  }`}
                >
                  <span
                    aria-hidden="true"
                    className="h-2 w-2 shrink-0 rounded-full"
                    style={{ background: dot }}
                  />
                  <span className="min-w-0 flex-1 truncate">{entry.label}</span>
                  {isCurrent && (
                    <span className="font-mono text-[9px] uppercase tracking-[0.14em] text-[var(--color-text-3)]">
                      Current
                    </span>
                  )}
                </Link>
              );
            })}
          </div>
        )}
      </div>

      {/* Desktop: underline-style nav tabs */}
      <div
        data-testid="sector-desktop-nav"
        className="ml-2 hidden min-w-0 flex-1 items-center overflow-x-auto overscroll-x-contain [scrollbar-width:none] sm:flex [&::-webkit-scrollbar]:hidden"
        style={{ gap: 4 }}
      >
        {links.map((link) => {
          const active = link === activeLink;
          return (
            <Link
              key={link.label}
              to={link.to}
              className={`relative flex items-center no-underline whitespace-nowrap shrink-0 transition-colors ${
                active
                  ? 'text-[var(--color-text-1)]'
                  : 'text-[var(--color-text-3)] hover:text-[rgba(235,229,213,0.65)]'
              }`}
              style={{
                height: 52,
                padding: '0 12px',
                fontSize: 13,
                fontWeight: active ? 600 : 400,
              }}
            >
              {link.label}
              {active && (
                <span
                  aria-hidden="true"
                  style={{
                    position: 'absolute',
                    bottom: -1,
                    left: 0,
                    right: 0,
                    height: 1.5,
                    backgroundColor: accent,
                  }}
                />
              )}
            </Link>
          );
        })}
      </div>
    </nav>
  );
}

// �� Pre-configured sector headers (NavLink arrays preserved verbatim) ��

export const POLITICS_LINKS: NavLink[] = [
  { label: 'Sectors', to: '/sectors' },
  { label: 'Dashboard', to: '/politics' },
  { label: 'Feed', to: '/' },
  { label: 'Agenda', to: '/agenda' },
  { label: 'Jobs', to: '/jobs' },
  { label: 'ACT', to: '/act' },
  { label: 'Petitions', to: '/act/petitions' },
  { label: 'People', to: '/politics/people' },
  { label: 'Legislation', to: '/politics/legislation' },
  { label: 'Committees', to: '/politics/committees' },
  { label: 'Activity', to: '/politics/activity' },
  { label: 'Trades', to: '/politics/trades' },
  { label: 'Compare', to: '/politics/compare' },
  { label: 'Find Rep', to: '/politics/find-rep' },
  { label: 'Influence Loops', to: '/influence/closed-loops' },
  { label: 'Forecasts', to: '/forecasts' },
  { label: 'Promises', to: '/promises' },
];

export const FINANCE_LINKS: NavLink[] = [
  { label: 'Sectors', to: '/sectors' },
  { label: 'Dashboard', to: '/finance' },
  { label: 'Institutions', to: '/finance/institutions' },
  { label: 'Lobbying', to: '/finance/lobbying' },
  { label: 'Contracts', to: '/finance/contracts' },
  { label: 'Enforcement', to: '/finance/enforcement' },
  // Insider Trades, Market Movers, News, Complaints moved to WTP Research
  { label: 'Compare', to: '/finance/compare' },
];

export const HEALTH_LINKS: NavLink[] = [
  { label: 'Sectors', to: '/sectors' },
  { label: 'Dashboard', to: '/health' },
  { label: 'Companies', to: '/health/companies' },
  { label: 'Lobbying', to: '/health/lobbying' },
  { label: 'Contracts', to: '/health/contracts' },
  { label: 'Enforcement', to: '/health/enforcement' },
  // Pipeline + FDA Approvals moved to WTP Research
  { label: 'Compare', to: '/health/compare' },
];

export const TECH_LINKS: NavLink[] = [
  { label: 'Sectors', to: '/sectors' },
  { label: 'Dashboard', to: '/technology' },
  { label: 'Companies', to: '/technology/companies' },
  // Patents moved to WTP Research
  { label: 'Lobbying', to: '/technology/lobbying' },
  { label: 'Contracts', to: '/technology/contracts' },
  { label: 'Enforcement', to: '/technology/enforcement' },
  { label: 'Compare', to: '/technology/compare' },
];

export function PoliticsSectorHeader({ flushBottom = false, feedSidebarMode = true }: { flushBottom?: boolean; feedSidebarMode?: boolean }) {
  return <SectorHeader sector="politics" links={POLITICS_LINKS} flushBottom={flushBottom} feedSidebarMode={feedSidebarMode} />;
}

export function FinanceSectorHeader() {
  return <SectorHeader sector="finance" links={FINANCE_LINKS} desktopSidebarMode />;
}

export function HealthSectorHeader() {
  return <SectorHeader sector="health" links={HEALTH_LINKS} desktopSidebarMode />;
}

export function TechSectorHeader() {
  return <SectorHeader sector="technology" links={TECH_LINKS} desktopSidebarMode />;
}

export const ENERGY_LINKS: NavLink[] = [
  { label: 'Sectors', to: '/sectors' },
  { label: 'Dashboard', to: '/energy' },
  { label: 'Companies', to: '/energy/companies' },
  { label: 'Lobbying', to: '/energy/lobbying' },
  { label: 'Contracts', to: '/energy/contracts' },
  { label: 'Enforcement', to: '/energy/enforcement' },
  { label: 'Compare', to: '/energy/compare' },
];

export function EnergySectorHeader() {
  return <SectorHeader sector="energy" links={ENERGY_LINKS} desktopSidebarMode />;
}

export const TRANSPORTATION_LINKS: NavLink[] = [
  { label: 'Sectors', to: '/sectors' },
  { label: 'Dashboard', to: '/transportation' },
  { label: 'Companies', to: '/transportation/companies' },
  { label: 'Lobbying', to: '/transportation/lobbying' },
  { label: 'Contracts', to: '/transportation/contracts' },
  { label: 'Enforcement', to: '/transportation/enforcement' },
  { label: 'Compare', to: '/transportation/compare' },
];

export function TransportationSectorHeader() {
  return <SectorHeader sector="transportation" links={TRANSPORTATION_LINKS} desktopSidebarMode />;
}

export const DEFENSE_LINKS: NavLink[] = [
  { label: 'Sectors', to: '/sectors' },
  { label: 'Dashboard', to: '/defense' },
  { label: 'Companies', to: '/defense/companies' },
  { label: 'Lobbying', to: '/defense/lobbying' },
  { label: 'Contracts', to: '/defense/contracts' },
  { label: 'Enforcement', to: '/defense/enforcement' },
  { label: 'Compare', to: '/defense/compare' },
];

export function DefenseSectorHeader() {
  return <SectorHeader sector="defense" links={DEFENSE_LINKS} desktopSidebarMode />;
}

export const CHEMICALS_LINKS: NavLink[] = [
  { label: 'Sectors', to: '/sectors' },
  { label: 'Dashboard', to: '/chemicals' },
  { label: 'Companies', to: '/chemicals/companies' },
  { label: 'Lobbying', to: '/chemicals/lobbying' },
  { label: 'Contracts', to: '/chemicals/contracts' },
  { label: 'Enforcement', to: '/chemicals/enforcement' },
  { label: 'Compare', to: '/chemicals/compare' },
];

export function ChemicalsSectorHeader() {
  return <SectorHeader sector="chemicals" links={CHEMICALS_LINKS} desktopSidebarMode />;
}

export const AGRICULTURE_LINKS: NavLink[] = [
  { label: 'Sectors', to: '/sectors' },
  { label: 'Dashboard', to: '/agriculture' },
  { label: 'Companies', to: '/agriculture/companies' },
  { label: 'Lobbying', to: '/agriculture/lobbying' },
  { label: 'Contracts', to: '/agriculture/contracts' },
  { label: 'Enforcement', to: '/agriculture/enforcement' },
  { label: 'Compare', to: '/agriculture/compare' },
];

export function AgricultureSectorHeader() {
  return <SectorHeader sector="agriculture" links={AGRICULTURE_LINKS} desktopSidebarMode />;
}

export const TELECOM_LINKS: NavLink[] = [
  { label: 'Sectors', to: '/sectors' },
  { label: 'Dashboard', to: '/telecom' },
  { label: 'Companies', to: '/telecom/companies' },
  { label: 'Lobbying', to: '/telecom/lobbying' },
  { label: 'Contracts', to: '/telecom/contracts' },
  { label: 'Enforcement', to: '/telecom/enforcement' },
  { label: 'Compare', to: '/telecom/compare' },
];

export function TelecomSectorHeader() {
  return <SectorHeader sector="telecom" links={TELECOM_LINKS} desktopSidebarMode />;
}

export const EDUCATION_LINKS: NavLink[] = [
  { label: 'Sectors', to: '/sectors' },
  { label: 'Dashboard', to: '/education' },
  { label: 'Companies', to: '/education/companies' },
  { label: 'Lobbying', to: '/education/lobbying' },
  { label: 'Contracts', to: '/education/contracts' },
  { label: 'Enforcement', to: '/education/enforcement' },
  { label: 'Compare', to: '/education/compare' },
];

export function EducationSectorHeader() {
  return <SectorHeader sector="education" links={EDUCATION_LINKS} desktopSidebarMode />;
}

const CIVIC_LINKS: NavLink[] = [
  { label: 'Sectors', to: '/sectors' },
  { label: 'Agenda', to: '/agenda' },
  { label: 'Promises', to: '/civic/promises' },
  { label: 'Proposals', to: '/civic/proposals' },
  { label: 'Badges', to: '/civic/badges' },
  { label: 'Verify', to: '/civic/verify' },
];

export function CivicSectorHeader() {
  return <SectorHeader sector="civic" links={CIVIC_LINKS} />;
}

