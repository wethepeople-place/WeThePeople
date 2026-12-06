import { describe, expect, it } from 'vitest';

import { ISSUE_TRENDS } from '../data/issueTrends';

describe('Hemp & Cannabis issue trend', () => {
  it('uses five sourced annual SAMHSA observations', () => {
    const series = ISSUE_TRENDS['hemp-cannabis'];

    expect(series.title).toBe('People reporting marijuana use in the past year');
    expect(series.unit).toBe('million people age 12+');
    expect(series.observations.map(({ value }) => value)).toEqual([
      53.181,
      61.901,
      61.816,
      64.194,
      61.59,
    ]);
    expect(series.source.publisher).toContain('SAMHSA');
    expect(series.source.url).toMatch(/^https:\/\//);
  });
});
