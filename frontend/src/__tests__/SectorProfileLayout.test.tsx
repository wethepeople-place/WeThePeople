import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';

import { SectorProfileLayout } from '../components/sector/SectorProfileLayout';
import type { SectorConfig } from '../components/sector/sectorConfig';

vi.mock('../components/CompanyLogo', () => ({ default: () => <div>Logo</div> }));
vi.mock('../components/SanctionsBadge', () => ({ default: () => null }));
vi.mock('../components/AnomalyBadge', () => ({ default: () => null }));
vi.mock('../components/ShareButton', () => ({ default: () => null }));
vi.mock('../components/WatchlistButton', () => ({ default: () => null }));

const config: SectorConfig = {
  key: 'health',
  label: 'Health',
  accent: '#E84A72',
  accentToken: '#E84A72',
  accentRGB: '232,74,114',
  Header: () => null,
  entityKey: 'companies',
  profilePath: (id) => `/health/${id}`,
  endpoints: { lobbying: '', contracts: '', enforcement: '' },
};

describe('SectorProfileLayout mobile navigation', () => {
  it('keeps every company section visible without a horizontal-only menu', () => {
    render(
      <MemoryRouter>
        <SectorProfileLayout
          config={config}
          detail={{ company_id: 'company-1', display_name: 'Example Company', ticker: null, sector_type: 'health', headquarters: null, logo_url: null }}
          stock={null}
          trends={null}
          tabs={[
            { key: 'lobbying', label: 'Lobbying', render: () => <div>Lobbying content</div> },
            { key: 'contracts', label: 'Contracts', render: () => <div>Contracts content</div> },
            { key: 'enforcement', label: 'Enforcement', render: () => <div>Enforcement content</div> },
          ]}
          activeTab="lobbying"
          onChangeTab={() => undefined}
          loading={false}
          error={null}
          companyIdParam="company-1"
          companiesPath="/health/companies"
        />
      </MemoryRouter>,
    );

    const navigation = screen.getByLabelText('Company profile sections');
    expect(navigation.textContent).toContain('Lobbying');
    expect(navigation.textContent).toContain('Contracts');
    expect(navigation.textContent).toContain('Enforcement');
    expect(navigation.querySelectorAll('.sector-profile-tab-button')).toHaveLength(3);
  });
});

it.each([
  ['KRW', '005380.KS', 'KRW 1,234'],
  ['INR', 'UPL.NS', 'INR 1,234.00'],
] as const)('shows %s with a trading date', (currency, symbol, expected) => {
    render(
      <MemoryRouter>
        <SectorProfileLayout
          config={config}
          detail={{ company_id: 'company-1', display_name: 'Example Company', ticker: null, sector_type: 'health', headquarters: null, logo_url: null }}
          stock={{ native_quote: { currency, symbol, amount: 1234, as_of: '2026-12-29T13:00:00+09:00', source: 'Yahoo Finance' } }}
          trends={null}
          tabs={[
            { key: 'lobbying', label: 'Lobbying', render: () => <div>Lobbying content</div> },
            { key: 'contracts', label: 'Contracts', render: () => <div>Contracts content</div> },
            { key: 'enforcement', label: 'Enforcement', render: () => <div>Enforcement content</div> },
          ]}
          activeTab="lobbying"
          onChangeTab={() => undefined}
          loading={false}
          error={null}
          companyIdParam="company-1"
          companiesPath="/health/companies"
        />
      </MemoryRouter>,
    );

    expect(screen.getByText(expected)).toBeTruthy();
    expect(screen.getByText(symbol)).toBeTruthy();
    expect(screen.getByText('2026-12-29')).toBeTruthy();
});
