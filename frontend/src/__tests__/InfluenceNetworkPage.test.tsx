import { fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { expect, it, vi } from 'vitest';
import type { InfluenceNetworkResponse } from '../api/influence';
import { fetchInfluenceNetwork } from '../api/influence';
import { networkView } from '../utils/networkView';
import InfluenceNetworkPage from '../pages/InfluenceNetworkPage';

vi.mock('../api/influence', () => ({ fetchInfluenceNetwork: vi.fn() }));
vi.mock('../components/InfluenceGraph', () => ({ default: () => <div>Graph</div> }));

const center = { id: 'person:p', type: 'person', label: 'Member' };
const direct = Array.from({ length: 100 }, (_, i) => ({
  node: { id: 'bill:' + i, label: 'Bill ' + i, type: 'bill', bill_id: String(i) },
  edge: { source: center.id, target: 'bill:' + i, type: 'legislation', years: [2024] },
}));
const company = { id: 'company:c', type: 'company', label: 'Company', entity_id: 'c', entity_type: 'finance' };
const other = { id: 'person:q', type: 'person', label: 'Other' };
const data: InfluenceNetworkResponse = {
  center, nodes: [center, company, other],
  edges: [{ source: company.id, target: other.id, type: 'donation' }],
  direct: [...direct, { node: company, edge: { source: center.id, target: company.id, type: 'trade', years: [2021, 2026], symbols: ['TEST'] } }],
  stats: { total_edges: 1, total_nodes: 3, bills: 0, companies: 1, persons: 2, tickers: 0, lobbying_issues: 0 },
};

it('keeps the selected first hop and hides isolated secondary links', () => {
  expect(networkView(data, new Set(['donation']), null, 80).edges).toHaveLength(0);
  expect(networkView(data, new Set(['trade', 'donation']), 2022, 80).edges).toHaveLength(2);
  expect(networkView(data, new Set(['trade', 'donation']), 2020, 80).edges).toHaveLength(0);
});

it('expands the full list and graph and filters before limiting', async () => {
  vi.mocked(fetchInfluenceNetwork).mockResolvedValue(data);
  render(<MemoryRouter initialEntries={['/influence/network/person/p']}>
    <Routes><Route path="/influence/network/:entityType/:entityId" element={<InfluenceNetworkPage />} /></Routes>
  </MemoryRouter>);
  expect(await screen.findByText('80 of 101 direct connections shown')).toBeTruthy();
  fireEvent.click(screen.getByText('Show 21 more'));
  expect(screen.getByText('101 of 101 direct connections shown')).toBeTruthy();
  expect(screen.getByText(/102 connections on graph/)).toBeTruthy();
  expect(screen.getByText('Bill 99').closest('a')?.getAttribute('href')).toBe('/politics/bill/99');
  fireEvent.click(screen.getByText('Show fewer'));
  fireEvent.click(screen.getByRole('checkbox', { name: 'Bills' }));
  expect(screen.getByText('Company').closest('a')?.getAttribute('href')).toBe('/influence/network/finance/c');
  expect(screen.queryByText('Bill 0')).toBeNull();
});
