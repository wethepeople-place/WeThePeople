import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join, relative, resolve } from 'node:path';
import { expect, it } from 'vitest';

const pagesDirectory = resolve(process.cwd(), 'src/pages');
const compatibilityCss = readFileSync(resolve(process.cwd(), 'src/styles/base.css'), 'utf8');

function sourceFiles(directory) {
  return readdirSync(directory).flatMap((name) => {
    const path = join(directory, name);
    return statSync(path).isDirectory() ? sourceFiles(path) : path.endsWith('.tsx') ? [path] : [];
  });
}

it('covers every legacy dark page shell and foreground in light mode', () => {
  const uncovered = [];

  for (const path of sourceFiles(pagesDirectory)) {
    const source = readFileSync(path, 'utf8');
    const staticClassNames = source.matchAll(/className\s*=\s*(?:"([^"]*)"|'([^']*)'|`([^`]*)`)/g);

    for (const match of staticClassNames) {
      const className = match[1] || match[2] || match[3] || '';
      if (!/min-h-(?:screen|\[)/.test(className)) continue;

      for (const background of className.matchAll(/bg-\[(#[0-9a-fA-F]{6})\]/g)) {
        const hex = background[1];
        const [red, green, blue] = [1, 3, 5].map((offset) => Number.parseInt(hex.slice(offset, offset + 2), 16));
        const luminance = (0.2126 * red + 0.7152 * green + 0.0722 * blue) / 255;
        if (luminance >= 0.32) continue;

        const selector = `[class*="bg-[${hex}]"`;
        if (!compatibilityCss.includes(selector)) {
          uncovered.push(`${relative(pagesDirectory, path)}: ${background[0]}`);
        }
      }

      if (className.split(/\s+/).includes('text-white') && !compatibilityCss.includes('main[class~="text-white"]')) {
        uncovered.push(`${relative(pagesDirectory, path)}: text-white`);
      }

      for (const foreground of className.matchAll(/text-\[(#[0-9a-fA-F]{6})\]/g)) {
        const hex = foreground[1];
        const [red, green, blue] = [1, 3, 5].map((offset) => Number.parseInt(hex.slice(offset, offset + 2), 16));
        const luminance = (0.2126 * red + 0.7152 * green + 0.0722 * blue) / 255;
        if (luminance < 0.6) continue;

        const selector = `[class~="text-[${hex}]"`;
        if (!compatibilityCss.includes(selector)) {
          uncovered.push(`${relative(pagesDirectory, path)}: ${foreground[0]}`);
        }
      }
    }
  }

  const sharedLegacyTextUtilities = [
    'text-slate-100', 'text-slate-200', 'text-slate-300',
    'text-slate-400', 'text-slate-500', 'text-slate-600',
    'text-white/10', 'text-white/20', 'text-white/25', 'text-white/30',
    'text-white/35', 'text-white/40', 'text-white/45', 'text-white/50',
    'text-white/55', 'text-white/60', 'text-white/70', 'text-white/75',
    'text-white/80',
  ];
  for (const utility of sharedLegacyTextUtilities) {
    if (!compatibilityCss.includes(`[class~="${utility}"]`)) uncovered.push(`shared utility: ${utility}`);
  }

  expect(uncovered, `Uncovered dark page shells:\n${uncovered.join('\n')}`).toEqual([]);
});

it('keeps the reported legacy-color routes on the modern theme scope', () => {
  const scopedPages = [
    'AgendaProposalModerationPage.tsx',
    'ForecastDiscoveryPage.tsx',
    'PromisesPage.tsx',
    'CandidatePromisesWorkspace.tsx',
    'ActHubPage.tsx',
    'RepresentativeLookupPage.tsx',
    'NewPetitionPage.tsx',
    'AgendaPage.tsx',
    'JobsPage.tsx',
  ];

  for (const page of scopedPages) {
    const source = readFileSync(resolve(pagesDirectory, page), 'utf8');
    expect(source, `${page} must retain the modern theme scope`).toContain('modern-theme-page');
  }

  const accountCss = readFileSync(resolve(pagesDirectory, 'AccountPage.css'), 'utf8');
  expect(accountCss).toContain('background: var(--color-bg)');
  expect(accountCss).not.toMatch(/background:\s*#(?:111725|090d15)/i);

  expect(compatibilityCss).toContain('.modern-theme-page');
  expect(compatibilityCss).toContain('background-color: var(--color-surface) !important');
  expect(compatibilityCss).toContain('color: var(--color-accent-text) !important');

  const appSource = readFileSync(resolve(process.cwd(), 'src/App.tsx'), 'utf8');
  expect(appSource).toContain('aria-label="Loading page"');
  expect(appSource).toContain('bg-[var(--color-bg)]');
  expect(appSource).toContain('border-[var(--color-accent)]');
  expect(appSource).not.toContain('border-blue-500');

  const actSource = readFileSync(resolve(pagesDirectory, 'ActHubPage.tsx'), 'utf8');
  expect(actSource).not.toContain('rgba(23,59,112');
});
