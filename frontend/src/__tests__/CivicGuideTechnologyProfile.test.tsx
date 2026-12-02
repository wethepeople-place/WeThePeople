import { afterEach, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import CivicGuide from '../components/ChatAgent';
import TechCompanyProfilePage from '../pages/TechCompanyProfilePage';

const profilePath = '/technology/microsoft';
const profileUrl = 'https://app.wethepeople.place' + profilePath;

vi.mock('../contexts/AuthContext', () => ({
  useAuth: () => ({ isAuthenticated: false }),
}));

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

it('opens the Microsoft profile cited in the Guide answer', async () => {
  // JSDOM does not implement scrolling.
  const scroll = Object.getOwnPropertyDescriptor(HTMLElement.prototype, 'scrollIntoView');
  Object.defineProperty(HTMLElement.prototype, 'scrollIntoView', { configurable: true, value: vi.fn() });
  vi.stubGlobal('fetch', vi.fn(async (url: string) => {
    const path = new URL(url, 'https://app.wethepeople.place').pathname;
    let body = {};
    if (path.endsWith('/lobbying/summary')) body = { total_filings: 195, total_income: 35534000, top_firms: {} };
    if (path.endsWith('/guide/remaining')) body = { remaining: 4, limit: 20 };
    if (path.endsWith('/guide/ask')) body = {
      answer: 'Microsoft Corporation (MSFT) is in the Technology sector.',
      action: { type: 'navigate', label: 'Open Microsoft profile', path: profilePath },
      sources: [{ label: 'Microsoft company profile', url: profileUrl }],
    };
    if (path.endsWith('/tech/companies/microsoft')) body = {
      company_id: 'microsoft', display_name: 'Microsoft Corporation', ticker: 'MSFT',
      sector_type: 'platform', patent_count: 0, contract_count: 2346, filing_count: 92,
    };
    return new Response(JSON.stringify(body));
  }));
  try {
    render(<MemoryRouter><Routes>
      <Route path="/" element={<CivicGuide />} />
      <Route path="/technology/:companyId" element={<TechCompanyProfilePage />} />
    </Routes></MemoryRouter>);

    fireEvent.click(screen.getByRole('button', { name: 'Open Civic Guide' }));
    fireEvent.change(screen.getByRole('textbox'), { target: { value: 'Find Microsoft' } });
    fireEvent.click(screen.getByRole('button', { name: 'Send message' }));
    const source = await screen.findByRole('link', { name: 'Microsoft company profile' });
    expect(source.getAttribute('href')).toBe(profileUrl);
    fireEvent.click(screen.getByRole('button', { name: 'Open Microsoft profile' }));
    expect(await screen.findByRole('heading', { name: 'Microsoft Corporation' })).toBeTruthy();
  } finally {
    if (scroll) Object.defineProperty(HTMLElement.prototype, 'scrollIntoView', scroll);
    else Reflect.deleteProperty(HTMLElement.prototype, 'scrollIntoView');
  }
});
