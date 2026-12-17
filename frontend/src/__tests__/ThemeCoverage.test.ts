import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join, relative, resolve } from 'node:path';
import { expect, it } from 'vitest';

const pagesDirectory = resolve(process.cwd(), 'src/pages');
const compatibilityCss = readFileSync(resolve(process.cwd(), 'src/styles/base.css'), 'utf8');

function sourceFiles(directory: string): string[] {
  return readdirSync(directory).flatMap((name) => {
    const path = join(directory, name);
    return statSync(path).isDirectory() ? sourceFiles(path) : path.endsWith('.tsx') ? [path] : [];
  });
}

it('covers every legacy dark page shell and foreground in light mode', () => {
  const uncovered: string[] = [];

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

  expect(uncovered, `Uncovered dark page shells:\n${uncovered.join('\n')}`).toEqual([]);
});
