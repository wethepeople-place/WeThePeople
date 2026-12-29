import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import baseline from '../pages/nammoSubsidiaryAwards.json';
import NammoSubsidiaryAwards, { hasNammoAwards, subsidiaryCount, validateSnapshot } from '../pages/NammoSubsidiaryAwards';

describe('Nammo subsidiary awards', () => {
  it('requires the reviewed directory identity', () => {
    expect(hasNammoAwards('nammo', 'Nammo AS')).toBe(true);
    expect(hasNammoAwards('nammo', 'Nammo Raufoss AS')).toBe(false);
    expect(hasNammoAwards('other', 'Nammo AS')).toBe(false);
  });

  it('separates direct totals and links each award to its own federal source', () => {
    const { container } = render(<NammoSubsidiaryAwards accent="#abcdef" />);
    expect(screen.getByText(/excluded from direct contract totals/)).toBeTruthy();
    expect(container.querySelectorAll('details')).toHaveLength(5);
    const links = Array.from(container.querySelectorAll('a'), a => a.href);
    expect(subsidiaryCount).toBe(37);
    expect(new Set(links).size).toBe(37);
    expect(links.every(url => url.startsWith('https://www.usaspending.gov/award/CONT_AWD_'))).toBe(true);
  });
});

it('accepts a new award but rejects a partial or duplicate feed', () => {
  const next = structuredClone(baseline);
  const group = next.groups[0];
  group.awards.push({ ...group.awards[0], id: 'CONT_AWD_ADDED' });
  expect(validateSnapshot(next)).toBe(true);
  group.awards.push(group.awards[0]);
  expect(validateSnapshot(next)).toBe(false);
  group.awards.splice(0, 2);
  expect(validateSnapshot(next)).toBe(false);
});
