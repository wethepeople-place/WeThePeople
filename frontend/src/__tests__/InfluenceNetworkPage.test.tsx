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
const company = {
  id: 'company:c',
  type: 'company',
  label: 'Company',
  entity_id: 'c',
  entity_type: 'finance',
};
const other = { id: 'person:q', type: 'person', label: 'Other' };
const data: InfluenceNetworkResponse = {
  center,
  nodes: [center, company, other],
  edges: [{ source: company.id, target: other.id, type: 'donation' }],
  direct: [
    ...direct,
    {
      node: company,
      edge: { source: center.id, target: company.id, type: 'trade', years: [2021, 2026], symbols: ['TEST'] },
    },
  ],
  stats: {
    total_edges: 1,
    total_nodes: 3,
    bills: 0,
    companies: 1,
    persons: 2,
    tickers: 0,
    lobbying_issues: 0,
  },
};

it('keeps the selected first hop and hides isolated secondary links', () => {
  expect(networkView(data, new Set(['donation']), null, 80).edges).toHaveLength(0);
  expect(networkView(data, new Set(['trade', 'donation']), 2022, 80).edges).toHaveLength(2);
  expect(networkView(data, new Set(['trade', 'donation']), 2020, 80).edges).toHaveLength(0);
});

function openNetwork() {
  vi.mocked(fetchInfluenceNetwork).mockResolvedValue(data);
  return render(
    <MemoryRouter initialEntries={['/influence/network/person/p']}>
      <Routes>
        <Route path="/influence/network/:entityType/:entityId" element={<InfluenceNetworkPage />} />
      </Routes>
    </MemoryRouter>,
  );
}

it('shows the split workspace, expands the list and selects the matching record', async () => {
  window.innerWidth = 1440;
  const page = openNetwork();
  expect(await screen.findByText('80 of 101 shown')).toBeTruthy();
  fireEvent.click(screen.getByText('Show 21 more'));
  expect(screen.getByText('101 of 101 shown')).toBeTruthy();
  fireEvent.click(screen.getByText('Bill 99'));
  expect(screen.getByText('View bill').getAttribute('href')).toBe('/politics/bill/99');
  fireEvent.click(screen.getByText('Show fewer'));
  fireEvent.change(screen.getByRole('searchbox'), { target: { value: 'TEST' } });
  expect(screen.getByText('Explore this network').getAttribute('href')).toBe('/influence/network/finance/c');
  expect(screen.queryByText('Bill 0')).toBeNull();
  page.unmount();
});

it('starts with the mobile list, then opens grouped categories and a filtered list', async () => {
  window.innerWidth = 390;
  const page = openNetwork();
  await screen.findByText('80 of 101 shown');
  expect(screen.getByText('List').getAttribute('aria-pressed')).toBe('true');
  fireEvent.click(screen.getByText('Graph'));
  fireEvent.click(screen.getByRole('button', { name: /1 Trades\s*Expand/ }));
  expect(screen.getByText('Inspect record')).toBeTruthy();
  fireEvent.click(screen.getByText('View list'));
  expect(screen.getByText('1 of 1 shown')).toBeTruthy();
  page.unmount();
});

it('combines state, party and chamber filters with a partial name', async () => {
  const people = ['CA', 'TX', 'CA', 'CA'].map((state, i) => ({
    person_id: 'member' + i,
    display_name: 'Alex ' + i,
    state,
    party: i === 2 ? 'R' : 'D',
    chamber: i === 3 ? 'senate' : 'house',
  }));
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: true, json: async () => ({ people, total: 4 }) }));
  const page = render(
    <MemoryRouter initialEntries={['/influence/network?browse=People']}>
      <InfluenceNetworkPage />
    </MemoryRouter>,
  );
  try {
    await screen.findByText('4 people');
    for (const [label, value] of [
      ['states', 'CA'],
      ['parties', 'D'],
      ['chambers', 'house'],
    ]) {
      fireEvent.change(screen.getByLabelText(label), { target: { value } });
    }
    fireEvent.change(screen.getByLabelText('Search person or company'), { target: { value: 'ale' } });
    expect(screen.getByText('Alex 0').closest('a')?.getAttribute('href')).toBe(
      '/influence/network/person/member0',
    );
    expect(screen.getByText('1 person')).toBeTruthy();
    expect(screen.getAllByText(/^Alex/)).toHaveLength(1);
  } finally {
    page.unmount();
    vi.unstubAllGlobals();
  }
});

it('searches the selected sector by ticker and links to its network', async () => {
  const institutions = [{ institution_id: 'bank', display_name: 'Example Bank', ticker: 'XYZ' }];
  vi.stubGlobal(
    'fetch',
    vi.fn().mockResolvedValue({ ok: true, json: async () => ({ institutions, total: 1 }) }),
  );
  const page = render(
    <MemoryRouter initialEntries={['/influence/network?browse=Companies&sector=finance&q=$xyz']}>
      <InfluenceNetworkPage />
    </MemoryRouter>,
  );
  try {
    const result = await screen.findByText('Example Bank');
    expect(result.closest('a')?.getAttribute('href')).toBe('/influence/network/finance/bank');
  } finally {
    page.unmount();
    vi.unstubAllGlobals();
  }
});
