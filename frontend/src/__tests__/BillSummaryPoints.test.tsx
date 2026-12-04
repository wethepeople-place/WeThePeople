import { render, screen, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import BillSummaryPoints, { collectBillSummaryPoints } from '../components/BillSummaryPoints';

describe('BillSummaryPoints', () => {
  it('shows no more than five short source-faithful points', () => {
    render(
      <BillSummaryPoints
        title="Veterans Access Act"
        summary="Veterans Access Act This bill creates a benefit. It expands eligibility. It funds counseling. It requires reports. It creates a study. It changes another program."
        label="What this bill does"
      />,
    );

    const list = screen.getByRole('list', { name: 'What this bill does bullet points' });
    expect(within(list).getAllByRole('listitem')).toHaveLength(5);
    expect(screen.queryByText(/changes another program/i)).toBeNull();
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
