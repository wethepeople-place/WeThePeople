import { render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';

import InstitutionPage from '../pages/InstitutionPage';

vi.mock('../components/SectorHeader', () => ({ FinanceSectorHeader: () => <div>Finance header</div> }));
vi.mock('../components/CompanyLogo', () => ({ default: () => <div>Logo</div> }));
vi.mock('../components/SanctionsBadge', () => ({ default: () => null }));
vi.mock('../components/AnomalyBadge', () => ({ default: () => null }));
vi.mock('../components/TrendChart', () => ({ default: () => null }));
vi.mock('../components/ShareButton', () => ({ default: () => <button type="button">Share</button> }));
vi.mock('../components/WatchlistButton', () => ({ default: () => null }));
vi.mock('../components/FinanceEnforcementReviewNotice', () => ({ default: () => <div>Source review</div> }));

vi.mock('../api/finance', () => ({
  getInstitutionDetail: vi.fn(async () => ({
    institution_id: 'hartford',
    display_name: 'The Hartford Financial Services',
    sector_type: 'insurance',
    sec_cik: '0000874766',
    ticker: 'HIG',
    headquarters: 'Hartford, Connecticut',
    logo_url: null,
    sanctions_status: null,
    complaint_count: 0,
    filing_count: 13,
  })),
  getInstitutionFilings: vi.fn(async () => ({ filings: [] })),
  getInstitutionFinancials: vi.fn(async () => ({ financials: [] })),
  getInstitutionStock: vi.fn(async () => ({ stock: null })),
  getInstitutionTrends: vi.fn(async () => ({ years: [], series: {} })),
  getInstitutionLobbying: vi.fn(async () => ({
    total: 1,
    filings: [{
      id: 1,
      registrant_name: 'RICH FEUER ANDERSON WITH A VERY LONG MOBILE NAME',
      client_name: 'THE HARTFORD FINANCIAL SERVICES GROUP',
      income: 50000,
      filing_year: 2026,
      filing_period: '1st Quarter',
      filing_uuid: 'filing-1',
      lobbying_issues: 'Financial institutions, insurance, and consumer policy.',
    }],
  })),
  getInstitutionInsiderTrades: vi.fn(async () => ({ trades: [] })),
  getInstitutionContracts: vi.fn(async () => ({ contracts: [], total: 0 })),
  getInstitutionEnforcement: vi.fn(async () => ({ actions: [], total: 0, total_penalties: 0 })),
  getInstitutionDonations: vi.fn(async () => ({ donations: [], total: 0 })),
  getInstitutionPressReleases: vi.fn(async () => ({ press_releases: [] })),
  getInstitutionFRED: vi.fn(async () => ({ observations: [] })),
  getInstitutionComplaints: vi.fn(async () => ({ complaints: [] })),
  getInstitutionComplaintSummary: vi.fn(async () => ({})),
}));

describe('InstitutionPage mobile layout', () => {
  it('stacks entity metadata, exposes all tabs in a grid, and wraps filing cards', async () => {
    render(
      <MemoryRouter initialEntries={['/finance/hartford']}>
        <Routes><Route path="/finance/:institution_id" element={<InstitutionPage />} /></Routes>
      </MemoryRouter>,
    );

    const navigation = await screen.findByLabelText('Institution profile sections');
    expect(navigation.className).toContain('grid-cols-2');
    expect(navigation.className).toContain('sm:grid-cols-3');
    expect(withinButtons(navigation)).toHaveLength(6);

    const entityLabel = screen.getByText('ENTITY');
    expect(entityLabel.parentElement?.className).toContain('col-span-2');

    const firm = await screen.findByText('RICH FEUER ANDERSON WITH A VERY LONG MOBILE NAME');
    await waitFor(() => expect(firm.className).toContain('[overflow-wrap:anywhere]'));
    expect(firm.closest('.overflow-hidden')).toBeTruthy();
  });
});

function withinButtons(element: HTMLElement) {
  return Array.from(element.querySelectorAll('button'));
}
