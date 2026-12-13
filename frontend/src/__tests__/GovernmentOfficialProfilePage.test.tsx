import { render, screen } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';

import GovernmentOfficialProfilePage from '../pages/GovernmentOfficialProfilePage';

describe('GovernmentOfficialProfilePage', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('renders the internal database profile and office actions', async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      json: async () => ({
        id: 'cicero:governor',
        display_name: 'Morgan Maryland',
        title: 'Governor',
        party: 'Democrat',
        district: { state: 'Maryland' },
        contacts: {
          phone: '410-555-0100',
          email: 'governor@example.gov',
          office_url: 'https://example.gov/governor',
        },
      }),
    });
    vi.stubGlobal('fetch', fetchMock);

    render(
      <MemoryRouter initialEntries={['/politics/officials/cicero%3Agovernor']}>
        <Routes>
          <Route path="/politics/officials/:officialId" element={<GovernmentOfficialProfilePage />} />
        </Routes>
      </MemoryRouter>,
    );

    expect(await screen.findByRole('heading', { name: 'Morgan Maryland' })).toBeTruthy();
    expect(screen.getByText('Governor')).toBeTruthy();
    expect(screen.getByRole('link', { name: 'Call office' }).getAttribute('href')).toBe('tel:4105550100');
    expect(screen.getByRole('link', { name: 'Email' }).getAttribute('href')).toBe('mailto:governor@example.gov');
    expect(screen.getByRole('link', { name: 'Official website' }).getAttribute('href')).toBe('https://example.gov/governor');
    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining('/lookup/official/cicero%3Agovernor'),
      expect.objectContaining({ cache: 'no-store', signal: expect.any(AbortSignal) }),
    );
  });
});
