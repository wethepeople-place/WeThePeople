import { fireEvent, render, screen, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import BillPipeline, { pipelineStageForStatus } from '../components/BillPipeline';


describe('BillPipeline', () => {
  it('maps complete lifecycle statuses into the correct stages', () => {
    expect(pipelineStageForStatus('passed_committee')).toBe('in_committee');
    expect(pipelineStageForStatus('president')).toBe('president');
    expect(pipelineStageForStatus('vetoed')).toBe('president');
    expect(pipelineStageForStatus('enacted')).toBe('became_law');
    expect(pipelineStageForStatus('unknown_future_status')).toBe('unclassified');
  });

  it('renders authoritative aggregate counts and selects a server-side stage', () => {
    const onStageClick = vi.fn();
    render(
      <BillPipeline
        statusCounts={{
          introduced: 2,
          in_committee: 1,
          passed_committee: 2,
          passed_house: 1,
          passed_both: 1,
          president: 1,
          vetoed: 1,
          enacted: 1,
        }}
        total={10}
        onStageClick={onStageClick}
      />,
    );

    const stages = screen.getByRole('group', { name: 'Bill pipeline stages' });
    expect(stages.classList.contains('grid-cols-2')).toBe(true);
    expect(stages.classList.contains('sm:grid-cols-4')).toBe(true);
    expect(stages.classList.contains('lg:flex')).toBe(true);

    const committee = screen.getByRole('button', { name: /committee/i });
    expect(committee.classList.contains('lg:flex-1')).toBe(true);
    expect(within(committee).getByText('3')).toBeTruthy();
    expect(within(committee).getByText('30%')).toBeTruthy();

    const president = screen.getByRole('button', { name: /president/i });
    expect(within(president).getByText('2')).toBeTruthy();
    expect(within(president).getByText('20%')).toBeTruthy();
    fireEvent.click(president);
    expect(onStageClick).toHaveBeenCalledWith('president');
  });
});

