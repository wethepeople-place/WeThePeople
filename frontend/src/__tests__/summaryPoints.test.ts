import { describe, expect, it } from 'vitest';
import { billSummaryToPoints, summaryToPoints } from '../utils/summaryPoints';

describe('summaryToPoints', () => {
  it('turns prose into at most five short points', () => {
    const points = summaryToPoints(
      'The bill creates a home-loan navigation program. It requires counseling for eligible veterans. ' +
        'It directs the VA to publish application guidance. It requires an annual report. ' +
        'It also commissions a separate study.',
    );

    expect(points).toHaveLength(5);
    expect(points[0]).toBe('The bill creates a home-loan navigation program.');
    expect(points[4]).toBe('It also commissions a separate study.');
  });

  it('preserves existing bullet lists and removes their markers', () => {
    expect(summaryToPoints('\u2022 First provision\n- Second provision\n3. Third provision')).toEqual([
      'First provision',
      'Second provision',
      'Third provision',
    ]);
  });

  it('keeps subject-list newlines when a title does not need stripping', () => {
    expect(billSummaryToPoints('Veterans housing\nMortgage counseling\nAnnual reporting', 'Different title')).toEqual([
      'Veterans housing',
      'Mortgage counseling',
      'Annual reporting',
    ]);
  });

  it('returns no points when no summary is available', () => {
    expect(summaryToPoints(null)).toEqual([]);
    expect(summaryToPoints('   ')).toEqual([]);
  });

  it('shortens unusually long provisions without cutting in the middle of a word', () => {
    const points = summaryToPoints(`The bill ${'creates a reporting requirement '.repeat(12)}.`);

    expect(points[0].length).toBeLessThanOrEqual(181);
    expect(points[0].endsWith('\u2026')).toBe(true);
    expect(points[0]).not.toContain('requirem\u2026');
  });
});
