import { describe, expect, it } from 'vitest';
import { summaryBulletPoints } from '../pages/BillDetailPage';

describe('summaryBulletPoints', () => {
  it('removes a repeated bill title and formats the official summary as sentences', () => {
    expect(summaryBulletPoints(
      'Test Affordability Act This bill updates federal permits. It also changes tax treatment.',
      'Test Affordability Act',
    )).toEqual([
      'This bill updates federal permits.',
      'It also changes tax treatment.',
    ]);
  });

  it('normalizes source whitespace without changing the official wording', () => {
    expect(summaryBulletPoints('  This bill changes one rule.\n\nIt preserves another.  ')).toEqual([
      'This bill changes one rule.',
      'It preserves another.',
    ]);
  });
});
