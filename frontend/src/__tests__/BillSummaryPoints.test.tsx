import { fireEvent, render, screen, within } from '@testing-library/react';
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
    expect(list.style.listStyleType).toBe('disc');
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

  it('shows two points until View more is opened', () => {
    render(<BillSummaryPoints
      summary="Creates a benefit. Expands eligibility. Funds counseling. Requires annual reports."
      collapsedCount={2}
      label="What this bill would do"
    />);

    const list = screen.getByRole('list', { name: 'What this bill would do bullet points' });
    expect(within(list).getAllByRole('listitem')).toHaveLength(2);
    fireEvent.click(screen.getByRole('button', { name: 'View 2 more' }));
    expect(within(list).getAllByRole('listitem')).toHaveLength(4);
    fireEvent.click(screen.getByRole('button', { name: 'View less' }));
    expect(within(list).getAllByRole('listitem')).toHaveLength(2);
  });
});
