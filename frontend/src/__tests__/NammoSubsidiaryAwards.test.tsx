import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import baseline from '../pages/nammoSubsidiaryAwards.json';
import SubsidiaryAwards, { awardProfile, validateSnapshot } from '../pages/SubsidiaryAwards';

describe('Nammo subsidiary awards', () => {
  it('requires the reviewed directory identity', () => {
    expect(awardProfile('nammo', 'Nammo AS')).toBeDefined();
    expect(awardProfile('nammo', 'Nammo Raufoss AS')).toBeUndefined();
    expect(awardProfile('other', 'Nammo AS')).toBeUndefined();
  });

  it('separates direct totals and links each award to its own federal source', () => {
    const { container } = render(<SubsidiaryAwards profile={awardProfile('nammo', 'Nammo AS')!} data={baseline} accent="#abcdef" />);
    expect(screen.getByText(/excluded from direct contract totals/)).toBeTruthy();
    expect(container.querySelectorAll('details')).toHaveLength(5);
    const links = Array.from(container.querySelectorAll('a'), a => a.href);
    expect(new Set(links).size).toBe(37);
    expect(links.every(url => url.startsWith('https://www.usaspending.gov/award/CONT_AWD_'))).toBe(true);
  });
});

it('accepts a new award but rejects a partial or duplicate feed', () => {
  const next = structuredClone(baseline);
  const group = next.groups[0];
  group.awards.push({ ...group.awards[0], id: 'CONT_AWD_ADDED' });
  expect(validateSnapshot(next, baseline)).toBe(true);
  group.awards.push(group.awards[0]);
  expect(validateSnapshot(next, baseline)).toBe(false);
  group.awards.splice(0, 2);
  expect(validateSnapshot(next, baseline)).toBe(false);
});

it.each([
  ['kratos', 'Kratos Defense & Security Solutions', 16],
  ['parsons', 'Parsons Corporation', 3],
] as const)('uses the reviewed recipient list for %s', (id, name, count) => {
  const profile = awardProfile(id, name)!;
  expect(validateSnapshot(profile.snapshot, profile.snapshot)).toBe(true);
  expect(validateSnapshot(baseline, profile.snapshot)).toBe(false);
  const { container } = render(<SubsidiaryAwards profile={profile} data={profile.snapshot} accent="#abcdef" />);
  expect(container.querySelectorAll('a')).toHaveLength(count);
  expect(container.textContent).toContain(name);
  if (id === 'kratos') {
    const labels = Array.from(container.querySelectorAll('summary small'), el => el.textContent);
    expect(labels).toEqual(['Recipient UEI PL89EHJU9KE4', 'Recipient UEI K6U1KDXWBP11']);
  }
});
