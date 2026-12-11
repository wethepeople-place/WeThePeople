import { render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';

import SystemPostsAdminPage from '../pages/SystemPostsAdminPage';

const mocks = vi.hoisted(() => ({ authedFetch: vi.fn() }));

vi.mock('../contexts/AuthContext', () => ({
  useAuth: () => ({
    user: { id: 1, email: 'admin@example.test', display_name: 'Admin', role: 'admin' },
    loading: false,
    authedFetch: mocks.authedFetch,
  }),
}));

describe('SystemPostsAdminPage', () => {
  it('shows durable source, publication, suppression, and backfill state', async () => {
    mocks.authedFetch.mockResolvedValueOnce(new Response(JSON.stringify({
      items: [{
        id: 'bill-action:8888', event_type: 'bill_action', label: 'Suppressed bill action',
        headline: 'H.R. 8888: Audit Test', summary: 'Text of measure as introduced.',
        occurred_at: '2026-12-11T00:00:00Z', issue: { slug: 'legislation', title: 'Legislation' },
        bill_id: 'hr8888-999', person: null, source_type: 'bill_action', source_record_id: '8888',
        source_label: 'Congress.gov', source_url: 'https://www.congress.gov/bill/999th-congress/house-bill/8888',
        publish_state: 'suppressed', suppression_reason: 'clerical_bill_action',
        backfill_status: 'backfilled', published_at: null,
        last_seen_at: '2026-12-11T01:00:00Z', updated_at: '2026-12-11T01:00:00Z',
      }],
      total: 1, next_offset: null, has_more: false,
      backfill: { total: 12, live: 2, backfilled: 10, pending: 0, failed: 0 },
    }), { status: 200, headers: { 'Content-Type': 'application/json' } }));

    render(<MemoryRouter><SystemPostsAdminPage /></MemoryRouter>);

    await waitFor(() => expect(screen.getByText('H.R. 8888: Audit Test')).toBeTruthy());
    expect(screen.getAllByText('Suppressed').length).toBeGreaterThan(0);
    expect(screen.getAllByText('Backfilled').length).toBeGreaterThan(0);
    expect(screen.getByText('Clerical Bill Action')).toBeTruthy();
    expect(screen.getByText('Bill Action #8888')).toBeTruthy();
    expect(screen.getByRole('link', { name: 'Congress.gov' }).getAttribute('href')).toContain('/house-bill/8888');
  });
});
