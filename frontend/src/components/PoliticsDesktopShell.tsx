import { type ReactNode } from 'react';
import { useLocation } from 'react-router-dom';

import FeedDesktopSidebar from './FeedDesktopSidebar';
import {
  AGRICULTURE_LINKS,
  CHEMICALS_LINKS,
  DEFENSE_LINKS,
  EDUCATION_LINKS,
  ENERGY_LINKS,
  FINANCE_LINKS,
  HEALTH_LINKS,
  POLITICS_LINKS,
  TECH_LINKS,
  TELECOM_LINKS,
  TRANSPORTATION_LINKS,
  type NavLink,
} from './SectorHeader';
import { SECTOR_ACCENTS } from '../lib/sectorAccents';

const POLITICS_PATHS = [
  /^\/$/,
  /^\/sectors\/?$/,
  /^\/issues(?:\/|$)/,
  /^\/jobs\/?$/,
  /^\/watch(?:\/|$)/,
  /^\/politics(?:\/|$)/,
  /^\/act(?:\/|$)/,
  /^\/run-for-office\/?$/,
  /^\/agenda(?:\/|$)/,
  /^\/forecasts(?:\/|$)/,
  /^\/promises(?:\/|$)/,
  /^\/messages\/?$/,
  /^\/influence\/closed-loops(?:\/|$)/,
];

export function usesPoliticsDesktopSidebar(pathname: string) {
  return POLITICS_PATHS.some((pattern) => pattern.test(pathname));
}

type DesktopSector = {
  key: string;
  label: string;
  basePath: string;
  links: NavLink[];
};

const DESKTOP_SECTORS: DesktopSector[] = [
  { key: 'finance', label: 'Finance', basePath: '/finance', links: FINANCE_LINKS },
  { key: 'health', label: 'Health', basePath: '/health', links: HEALTH_LINKS },
  { key: 'technology', label: 'Technology', basePath: '/technology', links: TECH_LINKS },
  { key: 'energy', label: 'Energy', basePath: '/energy', links: ENERGY_LINKS },
  { key: 'transportation', label: 'Transportation', basePath: '/transportation', links: TRANSPORTATION_LINKS },
  { key: 'defense', label: 'Defense', basePath: '/defense', links: DEFENSE_LINKS },
  { key: 'chemicals', label: 'Chemicals', basePath: '/chemicals', links: CHEMICALS_LINKS },
  { key: 'agriculture', label: 'Agriculture', basePath: '/agriculture', links: AGRICULTURE_LINKS },
  { key: 'telecom', label: 'Telecom', basePath: '/telecom', links: TELECOM_LINKS },
  { key: 'education', label: 'Education', basePath: '/education', links: EDUCATION_LINKS },
];

export function desktopSectorForPath(pathname: string): DesktopSector | null {
  if (usesPoliticsDesktopSidebar(pathname)) {
    return { key: 'politics', label: 'Politics', basePath: '/politics', links: POLITICS_LINKS };
  }
  return DESKTOP_SECTORS.find(
    (sector) => pathname === sector.basePath || pathname === `${sector.basePath}/` || pathname.startsWith(`${sector.basePath}/`),
  ) ?? null;
}

export default function PoliticsDesktopShell({ children }: { children: ReactNode }) {
  const { pathname, search } = useLocation();
  const embedded = new URLSearchParams(search).get('embed') === '1' || window.self !== window.top;
  const sector = desktopSectorForPath(pathname);

  if (embedded || !sector) return <>{children}</>;

  return (
    <div
      className="xl:grid xl:grid-cols-[184px_minmax(0,1fr)] xl:gap-4"
      data-testid="sector-desktop-shell"
      data-sector={sector.key}
    >
      <FeedDesktopSidebar
        sector={sector.key}
        label={sector.label}
        links={sector.links}
        accent={SECTOR_ACCENTS[sector.key]?.accent}
      />
      <div className="min-w-0">{children}</div>
    </div>
  );
}

