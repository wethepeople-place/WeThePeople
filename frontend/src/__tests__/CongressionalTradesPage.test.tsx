import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import CongressionalTradesPage from '../pages/CongressionalTradesPage';

vi.mock('../components/SectorHeader', () => ({ PoliticsSectorHeader: () => <div>Politics header</div> }));
vi.mock('../components/CSVExport', () => ({ default: () => <button type="button">Export CSV</button> }));
vi.mock('../components/TradeTimeline', () => ({ default: () => null }));
vi.mock('../api/client', () => ({ getApiBaseUrl: () => 'https://api.example.test' }));
vi.mock('../api/influence', () => ({ fetchTradeTimeline: vi.fn(async () => ({ trades: [] })) }));
vi.mock('@tanstack/react-virtual', () => ({
  useVirtualizer: () => ({ getVirtualItems: () => [], getTotalSize: () => 0, measureElement: () => undefined }),
}));

const trades = Array.from({ length: 60 }, (_, index) => ({
  id: index + 1,
  person_id: `person-${index + 1}`,
  member_name: `Member ${index + 1}`,
  ticker: `T${index + 1}`,
  asset_name: `Asset ${index + 1}`,
  transaction_type: index % 2 ? 'sale' : 'purchase',
  amount_range: '$1,001 - $15,000',
  disclosure_date: '2026-12-01',
  transaction_date: '2026-11-20',
  owner: 'Self',
  source_url: `https://example.test/filing/${index + 1}`,
  reporting_gap: '11 days',
}));

describe('CongressionalTradesPage mobile list', () => {
  beforeEach(() => {
    vi.stubGlobal('fetch', vi.fn(async () => ({
      ok: true,
      json: async () => ({ trades, total: 1318 }),
    })));
  });

  it('shows 25 mobile cards at a time without a nested scrolling table', async () => {
    render(<MemoryRouter><CongressionalTradesPage /></MemoryRouter>);

    const list = await screen.findByRole('list', { name: 'Congressional trades' });
    await waitFor(() => expect(within(list).getAllByRole('listitem')).toHaveLength(25));
    expect(list.className).toContain('md:hidden');

    fireEvent.click(screen.getByRole('button', { name: 'Show 25 more trades' }));
    expect(within(list).getAllByRole('listitem')).toHaveLength(50);

    const desktopTable = screen.getByRole('table');
    expect(desktopTable.parentElement?.className).toContain('md:block');
    expect(desktopTable.parentElement?.className).toContain('max-h-[70vh]');
  });
});
