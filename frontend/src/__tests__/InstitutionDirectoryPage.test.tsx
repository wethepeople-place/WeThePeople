import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import type { ReactNode } from 'react';
import { MemoryRouter, useLocation, useNavigate } from 'react-router-dom';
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

function TestRouterControls() {
  const location = useLocation();
  const navigate = useNavigate();
  return <>
    <output aria-label="Current query">{location.search}</output>
    <button onClick={() => navigate(-1)}>Back in history</button>
  </>;
}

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

  it('opens a shared sector filter and keeps the URL, selection, and cards in sync', async () => {
    render(
      <MemoryRouter initialEntries={['/finance/institutions?sector=bank&ref=dashboard']}>
        <InstitutionDirectoryPage />
        <TestRouterControls />
      </MemoryRouter>,
    );

    await screen.findByRole('heading', { name: 'Bank One' });
    expect(screen.queryByRole('heading', { name: 'Insurer One' })).toBeNull();

    fireEvent.change(screen.getByLabelText('Institution category'), { target: { value: 'insurance' } });
    await screen.findByRole('heading', { name: 'Insurer One' });
    expect(screen.queryByRole('heading', { name: 'Bank One' })).toBeNull();
    expect(screen.getByLabelText('Current query').textContent).toBe('?sector=insurance&ref=dashboard');

    fireEvent.click(screen.getByRole('button', { name: 'Back in history' }));
    await screen.findByRole('heading', { name: 'Bank One' });
    expect((screen.getByLabelText('Institution category') as HTMLSelectElement).value).toBe('bank');
  });
});
