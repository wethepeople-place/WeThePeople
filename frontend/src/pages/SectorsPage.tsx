import { ArrowRight } from 'lucide-react';
import { Link } from 'react-router-dom';

import { SECTORS } from '../data/sectors';
import { SECTOR_ACCENTS } from '../lib/sectorAccents';
import { PoliticsSectorHeader } from '../components/SectorHeader';

export default function SectorsPage() {
  return (
    <div className="min-h-screen bg-[#070b0c] text-[#ebe5d5]">
      <PoliticsSectorHeader />
      <main className="px-5 py-14 sm:px-8 lg:px-16">
      <section className="mx-auto max-w-[1400px]">
        <p className="mb-4 font-mono text-xs uppercase tracking-[0.24em] text-[#d4ae35]">
          Sector directory
        </p>
        <h1 className="max-w-4xl font-heading text-4xl font-semibold leading-tight sm:text-6xl">
          Follow power through every major sector.
        </h1>
        <p className="mt-5 max-w-3xl font-body text-base leading-7 text-white/60 sm:text-lg">
          Explore lobbying, government contracts, enforcement actions, institutions, and public
          officials across the systems shaping everyday life.
        </p>

        <div className="mt-12 grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {SECTORS.filter((sector) => sector.available).map((sector) => {
            const palette = SECTOR_ACCENTS[sector.slug] ?? SECTOR_ACCENTS.politics;
            return (
              <Link
                key={sector.slug}
                to={sector.route}
                className="group flex min-h-56 flex-col rounded-2xl border border-white/10 bg-white/[0.025] p-6 transition duration-200 hover:-translate-y-1 hover:border-white/20 hover:bg-white/[0.045]"
                style={{ boxShadow: `inset 0 2px 0 ${palette.accent}66` }}
              >
                <div className="flex items-start justify-between gap-4">
                  <span className="text-3xl" aria-hidden="true">{sector.icon}</span>
                  <span
                    className="rounded-full px-3 py-1 font-mono text-[10px] uppercase tracking-[0.18em]"
                    style={{ color: palette.text, background: palette.dim }}
                  >
                    Explore
                  </span>
                </div>
                <h2 className="mt-7 font-heading text-2xl font-semibold text-[#ebe5d5]">
                  {sector.name}
                </h2>
                <p className="mt-3 flex-1 font-body text-sm leading-6 text-white/55">
                  {sector.tagline}
                </p>
                <span
                  className="mt-6 flex items-center gap-2 font-mono text-xs uppercase tracking-[0.16em]"
                  style={{ color: palette.text }}
                >
                  Open sector
                  <ArrowRight size={15} className="transition-transform group-hover:translate-x-1" />
                </span>
              </Link>
            );
          })}
        </div>
      </section>
      </main>
    </div>
  );
}
