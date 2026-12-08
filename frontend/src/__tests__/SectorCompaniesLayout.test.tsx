import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it } from 'vitest';

import { SectorCompaniesLayout } from '../components/sector/SectorCompaniesLayout';
import type { SectorConfig } from '../components/sector/sectorConfig';

const config: SectorConfig = {
  key: 'defense',
  label: 'Defense',
  accent: '#4A7FDE',
  accentToken: '#4A7FDE',
  accentRGB: '74,127,222',
  Header: () => null,
  entityKey: 'companies',
  profilePath: (id) => `/defense/${id}`,
  endpoints: { lobbying: '', contracts: '', enforcement: '' },
};

const companies = [
  {
    company_id: 'rtx',
    display_name: 'RTX Corporation With A Long Mobile-Safe Name',
    ticker: 'RTX',
    headquarters: 'Arlington, VA',
    logo_url: null,
    sector_type: 'aerospace',
    lobbying: 215,
    contracts: 16962,
    enforcement: 7,
  },
];

describe('SectorCompaniesLayout', () => {
  it('provides shared mobile cards and contained filter controls', () => {
    const { container } = render(
      <MemoryRouter>
        <SectorCompaniesLayout
          config={config}
          title="Defense Companies"
          entities={companies}
          loading={false}
          subSectors={{ aerospace: { label: 'Aerospace', color: '#4A7FDE' } }}
          renderStats={(company) => [
            { label: 'Lobbying', value: company.lobbying },
            { label: 'Contracts', value: company.contracts },
            { label: 'Enforce', value: company.enforcement },
          ]}
        />
      </MemoryRouter>,
    );

    expect(screen.getByLabelText('Company type')).toBeTruthy();
    expect(screen.getByLabelText('Sort companies by')).toBeTruthy();
    expect(container.querySelector('.sector-company-mobile-results')).toBeTruthy();
    expect(container.querySelector('.sector-company-mobile-card')).toBeTruthy();
    expect(screen.getAllByText('RTX Corporation With A Long Mobile-Safe Name').length).toBeGreaterThan(0);
  });
});
