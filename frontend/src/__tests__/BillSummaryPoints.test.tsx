import { render, screen, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import BillSummaryPoints, { collectBillSummaryPoints } from '../components/BillSummaryPoints';

describe('BillSummaryPoints', () => {
  it('shows no more than four short source-faithful points with visible markers', () => {
    render(
      <BillSummaryPoints
        title="Veterans Access Act"
        summary="Veterans Access Act This bill creates a benefit. It expands eligibility. It funds counseling. It requires reports. It creates a study. It changes another program."
        label="What this bill does"
      />,
    );

    const list = screen.getByRole('list', { name: 'What this bill does bullet points' });
    expect(within(list).getAllByRole('listitem')).toHaveLength(4);
    expect(screen.queryByText(/creates a study/i)).toBeNull();
    expect(list).toHaveStyle({ listStyleType: 'disc' });
    within(list).getAllByRole('listitem').forEach((item) => {
      expect(item.textContent!.length).toBeLessThanOrEqual(110);
    });
  });

  it('uses official subjects to fill sparse summaries without inventing claims', () => {
    expect(collectBillSummaryPoints({
      summary: 'Creates a home-loan navigator program.',
      subjects: ['Veterans housing', 'Mortgage counseling', 'Annual reporting'],
    })).toEqual([
      'Creates a home-loan navigator program.',
      'Veterans housing',
      'Mortgage counseling',
      'Annual reporting',
    ]);
  });
});
