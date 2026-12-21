import { render, screen, waitFor } from '@testing-library/react';
import type { ReactNode } from 'react';
import { MemoryRouter } from 'react-router-dom';
import { beforeAll, describe, expect, it, vi } from 'vitest';

import InstitutionDirectoryPage from '../pages/InstitutionDirectoryPage';

vi.mock('../components/SectorHeader', () => ({ FinanceSectorHeader: () => <div>Finance header</div> }));
vi.mock('../components/CompanyLogo', () => ({ default: () => <div>Logo</div> }));
vi.mock('../components/SpotlightCard', () => ({ default: ({ children, className }: { children: ReactNode; className?: string }) => <div className={className}>{children}</div> }));
vi.mock('../api/finance', () => ({
  getInstitutions: vi.fn(async () => ({
    institutions: [
      { institution_id: 'bank-one', display_name: 'Bank One', sector_type: 'bank', ticker: 'ONE', headquarters: null, logo_url: null, contract_count: 2 },
      { institution_id: 'insurer-one', display_name: 'Insurer One', sector_type: 'insurance', ticker: null, headquarters: null, logo_url: null, contract_count: 0 },
    ],
  })),
}));

describe('InstitutionDirectoryPage mobile filters', () => {
  beforeAll(() => {
    vi.stubGlobal('IntersectionObserver', class {
      observe() {}
      unobserve() {}
      disconnect() {}
    });
  });

  it('uses a compact category select instead of a horizontal-only chip row', async () => {
    render(
      <MemoryRouter>
        <InstitutionDirectoryPage />
      </MemoryRouter>,
    );

    const select = screen.getByLabelText('Institution category');
    expect(select.className).toContain('w-full');
    await waitFor(() => expect(screen.getByRole('option', { name: 'BANK (1)' })).toBeTruthy());
    expect(screen.getByRole('option', { name: 'INSURANCE (1)' })).toBeTruthy();

    const desktopFilters = screen.getByLabelText('Institution category shortcuts');
    expect(desktopFilters?.className).toContain('hidden');
  });
});
