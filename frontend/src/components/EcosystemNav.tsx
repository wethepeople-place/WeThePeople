/**
 * EcosystemNav - Cross-site navigation bar for the WTP ecosystem (core site).
 *
 * Matches the "WTP Ecosystem Sites" design spec (Apr 2026). Lives as a 52px
 * sticky bar at the top of every page on wethepeople.place so users can
 * jump to the sibling sites (Verify / Research / Journal) without hunting
 * for a link.
 *
 *   - Left:   gold-bordered "WTP" mark + wordmark, links to /
 *   - Center: pill switcher (Civic / Verify / Research / Journal) where
 *             each link navigates to the sibling subdomain. Active state
 *             is colored in that site's accent.
 *   - Right:  Log in + Sign up buttons (signed-out) or UserMenu pill
 *             (signed-in). Replaces the old "active site identifier"
 *             which was a redundant duplicate of the switcher's active
 *             state and routinely overlapped a separate floating
 *             UserMenu pill.
 *
 * This file is the core-site inline copy. The sibling sites keep their own
 * inlined copies under `sites/{verify,research,journal}/src/components/`
 * because TypeScript's Bundler moduleResolution cannot walk up into a
 * sibling project's node_modules. Keep the four copies in sync visually.
 * On sibling sites the auth controls link out to the core site's
 * /login + /signup since auth lives there.
 */

import UserMenu from './UserMenu';
import { useAuth } from '../contexts/AuthContext';
import { Search, Sparkles, SquarePen } from 'lucide-react';
import { Link } from 'react-router-dom';
import { openGlobalSearch } from './searchBus';
import useMobileHeaderAutoHide from '../hooks/useMobileHeaderAutoHide';

type EcosystemSite = 'core' | 'civic' | 'verify' | 'research' | 'journal';

interface EcosystemNavProps {
  /** Highlights the current site in the switcher. Defaults to 'core'. */
  active?: EcosystemSite;
}

interface SiteDef {
  key: EcosystemSite;
  name: string;
  display: string;
  href: string;
  accent: string;
  dim: string;
  text: string;
  mark: string;
}

const SITES: Record<Exclude<EcosystemSite, 'core'>, SiteDef> & { core: SiteDef } = {
  core: {
    key: 'core',
    name: 'WeThePeople',
    display: 'WeThePeople',
    href: 'https://app.wethepeople.place',
    accent: '#C5A028',
    dim: 'rgba(197,160,40,0.12)',
    text: '#D8B84A',
    mark: 'WTP',
  },
  civic: {
    key: 'civic',
    name: 'Agenda',
    display: 'Agenda',
    href: '/agenda',
    accent: '#C5A028',
    dim: 'rgba(197,160,40,0.12)',
    text: '#D8B84A',
    mark: 'CIV',
  },
  verify: {
    key: 'verify',
    name: 'Verify',
    display: 'Verify',
    href: 'https://verify.wethepeople.place',
    accent: '#10B981',
    dim: 'rgba(16,185,129,0.12)',
    text: '#3DD5C7',
    mark: 'VFY',
  },
  research: {
    key: 'research',
    name: 'Research',
    display: 'Research',
    href: 'https://research.wethepeople.place',
    accent: '#8B5CF6',
    dim: 'rgba(139,92,246,0.12)',
    text: '#A78BFA',
    mark: 'RSH',
  },
  journal: {
    key: 'journal',
    name: 'Journal',
    display: 'The Influence Journal',
    href: 'https://journal.wethepeople.place',
    accent: '#E63946',
    dim: 'rgba(230,57,70,0.12)',
    text: '#EF5765',
    mark: 'JNL',
  },
};

// Tokenless palette - baked so the nav looks identical across all sites.
const T2 = 'rgba(235,229,213,0.5)';
const BORDER = 'rgba(255,255,255,0.06)';
const GOLD = '#C5A028';

const PLAYFAIR = "'Playfair Display', Georgia, serif";
const INTER = "'Inter', sans-serif";

export default function EcosystemNav(_props: EcosystemNavProps) {
  const { isAuthenticated } = useAuth();
  useMobileHeaderAutoHide();

  return (
    <>
      <style>{`
        :root { --wtp-sticky-header-offset: 104px; }

        @media (max-width: 639px) {
          :root { --wtp-sticky-header-offset: 44px; }
          html.wtp-mobile-header-hidden { --wtp-sticky-header-offset: 0px; }

          .wtp-ecosystem-nav,
          .wtp-sector-header {
            height: 44px !important;
            transition: transform 180ms ease, box-shadow 180ms ease;
            will-change: transform;
          }

          body:has(.wtp-sector-header) .wtp-ecosystem-nav { display: none !important; }
          body:has(.wtp-sector-header) .wtp-sector-header { top: 0 !important; }

          html.wtp-mobile-header-hidden .wtp-ecosystem-nav,
          html.wtp-mobile-header-hidden .wtp-sector-header {
            transform: translateY(-100%);
            pointer-events: none;
          }
        }
      `}</style>
      <nav
        aria-label="WeThePeople ecosystem"
        className="wtp-ecosystem-nav sticky top-0 z-[60] w-full overflow-visible px-2 sm:px-7"
        style={{
          display: 'flex',
          alignItems: 'center',
          height: 52,
          borderBottom: `1px solid ${BORDER}`,
          background: 'rgba(7,9,12,0.92)',
          backdropFilter: 'blur(12px)',
          WebkitBackdropFilter: 'blur(12px)',
          flexShrink: 0,
          gap: 0,
        }}
      >
        {/* WTP home link - gold-bordered "WTP" + wordmark */}
        <a
          href={SITES.core.href}
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: 8,
            paddingRight: 8,
            marginRight: 6,
            borderRight: `1px solid ${BORDER}`,
            textDecoration: 'none',
            height: 52,
          }}
        >
          <div
            aria-hidden
            style={{
              width: 24,
              height: 24,
              border: '1.5px solid rgba(197,160,40,0.6)',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              fontFamily: PLAYFAIR,
              fontSize: 8,
              fontWeight: 700,
              fontStyle: 'italic',
              color: GOLD,
            }}
          >
            WTP
          </div>
          <span className="hidden sm:inline" style={{ fontFamily: INTER, fontSize: 12, fontWeight: 600, color: T2 }}>
            WeThePeople
          </span>
        </a>

        <div style={{ marginLeft: 'auto', display: 'flex', alignItems: 'center', gap: 12 }}>
          <Link
            to="/videos?compose=1"
            aria-label="Create a civic post"
            className="hidden min-h-9 items-center gap-2 rounded-lg border border-white/10 bg-white/[.04] px-3 text-xs font-bold text-white/80 no-underline transition hover:border-white/20 hover:bg-white/[.08] hover:text-white focus-visible:ring-2 focus-visible:ring-[#38BDF8] lg:inline-flex"
          >
            <SquarePen className="h-4 w-4" aria-hidden="true" />
            <span>Post</span>
          </Link>
          <a
            href="/agenda?quiz=1"
            aria-label="Take agenda quiz"
            className="inline-flex min-h-9 items-center gap-2 rounded-lg border border-[#C5A028] bg-[#C5A028] px-2.5 text-xs font-black text-[#07090C] no-underline transition hover:bg-[#D8B84A] sm:px-3"
          >
            <Sparkles className="h-4 w-4" aria-hidden="true" />
            <span className="hidden sm:inline">Take Quiz</span>
            <span className="sm:hidden">Quiz</span>
          </a>
          <button
            type="button"
            onClick={openGlobalSearch}
            aria-label="Search WeThePeople"
            title="Search (Ctrl+K)"
            className="flex min-h-9 items-center gap-2 rounded-lg border border-white/10 bg-white/[.04] px-2.5 text-white/70 transition hover:border-white/20 hover:bg-white/[.08] hover:text-white sm:px-3"
          >
            <Search className="h-4 w-4" aria-hidden="true" />
            <span className="hidden text-xs font-semibold sm:inline">Search</span>
            <kbd className="hidden rounded border border-white/10 bg-black/20 px-1.5 py-0.5 text-[9px] text-white/35 lg:inline">Ctrl K</kbd>
          </button>

        {/* Authentication controls stay in the same position on every page. */}
        <div
          className="hidden md:flex"
          style={{
            alignItems: 'center',
            gap: 16,
          }}
        >
          {isAuthenticated ? (
            <UserMenu />
          ) : (
            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <a
                href="https://app.wethepeople.place/login"
                className="no-underline"
                style={{
                  padding: '6px 14px',
                  borderRadius: 6,
                  fontFamily: INTER,
                  fontSize: 13,
                  fontWeight: 600,
                  color: T2,
                  background: 'transparent',
                  border: `1px solid ${BORDER}`,
                  textDecoration: 'none',
                }}
              >
                Log in
              </a>
              <a
                href="https://app.wethepeople.place/signup"
                className="no-underline"
                style={{
                  padding: '6px 14px',
                  borderRadius: 6,
                  fontFamily: INTER,
                  fontSize: 13,
                  fontWeight: 600,
                  color: '#07090C',
                  background: GOLD,
                  border: `1px solid ${GOLD}`,
                  textDecoration: 'none',
                }}
              >
                Sign up
              </a>
            </div>
          )}
        </div>
        </div>
      </nav>
    </>
  );
}

