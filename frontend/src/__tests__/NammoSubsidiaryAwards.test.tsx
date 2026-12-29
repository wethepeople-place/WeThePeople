import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import NammoSubsidiaryAwards, { hasNammoAwards, subsidiaryCount } from '../pages/NammoSubsidiaryAwards';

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
