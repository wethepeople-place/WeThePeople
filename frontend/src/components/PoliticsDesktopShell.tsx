import { type ReactNode } from 'react';
import { useLocation } from 'react-router-dom';

import FeedDesktopSidebar from './FeedDesktopSidebar';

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
  /^\/influence\/closed-loops(?:\/|$)/,
];

export function usesPoliticsDesktopSidebar(pathname: string) {
  return POLITICS_PATHS.some((pattern) => pattern.test(pathname));
}

export default function PoliticsDesktopShell({ children }: { children: ReactNode }) {
  const { pathname, search } = useLocation();
  const embedded = new URLSearchParams(search).get('embed') === '1' || window.self !== window.top;

  if (embedded || !usesPoliticsDesktopSidebar(pathname)) return <>{children}</>;

  return (
    <div
      className="xl:grid xl:grid-cols-[220px_minmax(0,1fr)] xl:gap-6"
      data-testid="politics-desktop-shell"
    >
      <FeedDesktopSidebar />
      <div className="min-w-0">{children}</div>
    </div>
  );
}

