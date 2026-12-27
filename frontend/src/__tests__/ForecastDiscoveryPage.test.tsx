import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, expect, it, vi } from 'vitest';

import ForecastDiscoveryPage from '../pages/ForecastDiscoveryPage';

const auth = vi.hoisted(() => ({ isAuthenticated: false }));
vi.mock('../contexts/AuthContext', () => ({ useAuth: () => auth }));

afterEach(() => { vi.unstubAllGlobals(); window.localStorage.clear(); auth.isAuthenticated = false; });

const communityMarket = {
  id: 1, market_type: 'bill', subject_id: 'hr2725-119', question: 'Will H.R. 2725 become law?',
  options: [{ key: 'yes', label: 'Yes', responses: null, share: null }, { key: 'no', label: 'No', responses: null, share: null }],
  status: 'open', closes_at: '2027-01-03T00:00:00Z', source_url: 'https://www.congress.gov/bill/119th-congress/house-bill/2725',
  response_count: null, privacy_threshold: 5, current_user_choice: null, resolved_option: null, resolution_source_url: null, resolution_reason: null, resolved_at: null, rules: 'No money.',
  context_title: 'Affordable Housing Credit Improvement Act',
  context_bullets: ['Expands the number of affordable rental homes supported by the federal housing tax credit.', 'Changes financing rules intended to make affordable housing projects easier to build.'],
  context_source: 'Congress.gov / CRS',
};

const secondCommunityMarket = {
  ...communityMarket,
  id: 3,
  subject_id: 's2299-119',
  question: 'Will the Senate vote on S. 2299 before recess?',
  closes_at: '2026-12-20T00:00:00Z',
  context_title: 'Second tracked bill',
  context_bullets: ['A second question keeps forecast discovery compact and navigable.'],
};

const relatedExternal = {
  id: 2, provider_market_id: 'pm-2', question: 'Will H.R. 2725 become law?',
  outcomes: [{ key: 'yes', label: 'Yes', probability: 61, responses: null, share: null }, { key: 'no', label: 'No', probability: 39, responses: null, share: null }],
  volume: 5000, liquidity: 2000, closes_at: '2027-01-03T00:00:00Z',
  source_url: 'https://polymarket.com/event/hr-2725', observed_at: '2026-12-04T06:51:00Z',
  quality_score: 100, matched_market_id: 1, label: 'Polymarket market-implied probability',
  response_count: null, privacy_threshold: 5, current_user_choice: null, rules: 'No money.',
};

const economyExternal = {
  ...relatedExternal,
  id: 4,
  provider_market_id: 'pm-economy-1',
  question: 'Will the Federal Reserve cut interest rates before July 2027?',
  source_url: 'https://polymarket.com/event/fed-rate-cut',
};

const secondEconomyExternal = {
  ...relatedExternal,
  id: 5,
  provider_market_id: 'pm-economy-2',
  question: 'Will US inflation fall below 2% before 2027?',
  source_url: 'https://polymarket.com/event/us-inflation',
};

const forecastTopics = {
  total: 3,
  items: [
    { agenda_number: 1, slug: 'economy', title: 'Economy and cost of living' },
    { agenda_number: 2, slug: 'immigration', title: 'Immigration' },
    { agenda_number: 3, slug: 'health-care-reform', title: 'Health care reform' },
  ],
  posting_topics: [],
};

function forecastFetch() {
  return vi.fn((urlValue: string, init?: RequestInit) => {
    const url = String(urlValue);
    if (url.endsWith('/issues')) {
      return Promise.resolve({ ok: true, json: async () => forecastTopics });
    }
    if (url.includes('/forecasts/bills/hr2725-119') && init?.method === 'PUT') {
      return Promise.resolve({ ok: true, json: async () => ({ ...communityMarket, current_user_choice: 'yes' }) });
    }
    if (url.includes('/forecasts/external/2') && init?.method === 'PUT') {
      return Promise.resolve({ ok: true, json: async () => ({ ...relatedExternal, current_user_choice: 'yes' }) });
    }
    if (url.includes('/forecasts/external')) {
      return Promise.resolve({ ok: true, json: async () => ({ provider: 'polymarket', total: 1, items: [relatedExternal] }) });
    }
    return Promise.resolve({ ok: true, json: async () => ({ privacy_threshold: 5, items: [communityMarket, secondCommunityMarket] }) });
  });
}

it('lets a person forecast first and then reveals community and related Polymarket context', async () => {
  const fetchMock = forecastFetch();
  vi.stubGlobal('fetch', fetchMock);
  render(<MemoryRouter><ForecastDiscoveryPage /></MemoryRouter>);

  expect(await screen.findAllByRole('heading', { name: 'Will H.R. 2725 become law?' })).toHaveLength(2);
  expect(screen.getByRole('region', { name: 'Open forecasts' }).className).not.toContain('grid-cols-2');
  expect(screen.queryByText(/61%/)).toBeNull();
  expect(screen.getByRole('region', { name: 'Expert quick read' })).toBeTruthy();
  expect(screen.getByText(/Expands the number of affordable rental homes/)).toBeTruthy();
  expect(screen.getByText('Related Polymarket odds are ready after your forecast.')).toBeTruthy();

  fireEvent.click(screen.getByRole('button', { name: 'Predict Yes' }));
  expect(await screen.findByText('You forecast Yes')).toBeTruthy();
  expect(screen.getByRole('region', { name: 'Forecast comparison' })).toBeTruthy();
  expect(screen.getByText(/61%/)).toBeTruthy();
  expect(fetchMock).toHaveBeenCalledWith(expect.stringContaining('/forecasts/bills/hr2725-119'), expect.objectContaining({ method: 'PUT' }));
});

it('shows WeThePeople and Polymarket forecasts together and reveals external odds only after the user chooses', async () => {
  vi.stubGlobal('fetch', forecastFetch());
  render(<MemoryRouter initialEntries={['/forecasts?source=polymarket']}><ForecastDiscoveryPage /></MemoryRouter>);

  expect(await screen.findByRole('heading', { name: 'Make your private forecast.' })).toBeTruthy();
  expect(await screen.findByRole('heading', { name: 'Forecast first. Then reveal the odds.' })).toBeTruthy();
  expect(screen.getAllByRole('heading', { name: relatedExternal.question })).toHaveLength(2);
  expect(screen.queryByText(/61%/)).toBeNull();
  fireEvent.click(screen.getByRole('button', { name: 'Predict Yes: Will H.R. 2725 become law?' }));
  expect(await screen.findByRole('region', { name: 'Polymarket comparison' })).toBeTruthy();
  expect(screen.getByText(/61%/)).toBeTruthy();
});

it('loads the next Polymarket page when the selected topic has only one loaded forecast', async () => {
  const scrollIntoView = vi.fn();
  Object.defineProperty(HTMLElement.prototype, 'scrollIntoView', { configurable: true, value: scrollIntoView });
  vi.stubGlobal('requestAnimationFrame', (callback: FrameRequestCallback) => { callback(0); return 1; });
  const fetchMock = vi.fn((urlValue: string) => {
    const url = String(urlValue);
    if (url.endsWith('/issues')) {
      return Promise.resolve({ ok: true, json: async () => forecastTopics });
    }
    if (url.includes('/forecasts/external')) {
      if (url.includes('offset=1')) {
        return Promise.resolve({ ok: true, json: async () => ({ provider: 'polymarket', total: 2, limit: 100, offset: 1, items: [secondEconomyExternal] }) });
      }
      return Promise.resolve({ ok: true, json: async () => ({ provider: 'polymarket', total: 2, limit: 100, offset: 0, items: [economyExternal] }) });
    }
    return Promise.resolve({ ok: true, json: async () => ({ privacy_threshold: 5, items: [communityMarket] }) });
  });
  vi.stubGlobal('fetch', fetchMock);
  render(<MemoryRouter initialEntries={['/forecasts?source=polymarket']}><ForecastDiscoveryPage /></MemoryRouter>);

  expect(await screen.findByRole('heading', { name: economyExternal.question })).toBeTruthy();
  expect(screen.getByText('Forecast 1 of 1+')).toBeTruthy();
  fireEvent.click(screen.getByRole('button', { name: /Next forecast/ }));

  expect(await screen.findByRole('heading', { name: secondEconomyExternal.question })).toBeTruthy();
  expect(fetchMock).toHaveBeenCalledWith(expect.stringContaining('offset=1'), expect.anything());
  expect(scrollIntoView).toHaveBeenCalledWith({ behavior: 'smooth', block: 'start' });
});

it('keeps one featured community forecast visible and scrolls the next forecast into view', async () => {
  const scrollIntoView = vi.fn();
  Object.defineProperty(HTMLElement.prototype, 'scrollIntoView', { configurable: true, value: scrollIntoView });
  vi.stubGlobal('requestAnimationFrame', (callback: FrameRequestCallback) => { callback(0); return 1; });
  vi.stubGlobal('fetch', forecastFetch());
  render(<MemoryRouter><ForecastDiscoveryPage /></MemoryRouter>);

  expect(await screen.findAllByRole('heading', { name: 'Will H.R. 2725 become law?' })).toHaveLength(2);
  expect(screen.getByRole('complementary', { name: 'Up next in community forecasts' })).toBeTruthy();
  expect(screen.queryByRole('heading', { name: 'Will the Senate vote on S. 2299 before recess?' })).toBeNull();

  fireEvent.click(screen.getByRole('button', { name: 'Next forecast' }));
  expect(await screen.findByRole('heading', { name: 'Will the Senate vote on S. 2299 before recess?' })).toBeTruthy();
  expect(screen.getByText('Forecast 2 of 2')).toBeTruthy();
  expect(screen.getAllByRole('list', { name: 'Forecasting steps' })).toHaveLength(2);
  expect(scrollIntoView).toHaveBeenCalledWith({ behavior: 'smooth', block: 'start' });
});

it('does not pretend unrelated forecasts match a representative URL', async () => {
  vi.stubGlobal('fetch', forecastFetch());
  render(<MemoryRouter initialEntries={['/forecasts?person_id=chris_van_hollen']}><ForecastDiscoveryPage /></MemoryRouter>);

  expect(await screen.findByRole('heading', { name: 'Forecasts involving Chris Van Hollen' })).toBeTruthy();
  await waitFor(() => expect(screen.getByText(/No open forecast currently names Chris Van Hollen/)).toBeTruthy());
  expect(screen.getByRole('button', { name: 'View all open forecasts' })).toBeTruthy();
});

it('scopes agenda forecast routes to the selected issue', async () => {
  const fetchMock = vi.fn((urlValue: string) => {
    const url = String(urlValue);
    if (url.endsWith('/issues')) {
      return Promise.resolve({ ok: true, json: async () => forecastTopics });
    }
    if (url.includes('/forecasts/external')) {
      return Promise.resolve({ ok: true, json: async () => ({ provider: 'polymarket', total: 0, limit: 100, offset: 0, items: [] }) });
    }
    return Promise.resolve({ ok: true, json: async () => ({ privacy_threshold: 5, items: [] }) });
  });
  vi.stubGlobal('fetch', fetchMock);
  render(<MemoryRouter initialEntries={['/forecasts?issue=immigration']}><ForecastDiscoveryPage /></MemoryRouter>);

  expect(await screen.findByRole('heading', { name: 'Immigration forecasts' })).toBeTruthy();
  expect(await screen.findByRole('option', { name: '#1 Economy and cost of living' })).toBeTruthy();
  expect(screen.getByRole('option', { name: '#2 Immigration' })).toBeTruthy();
  expect(screen.getByRole('option', { name: '#3 Health care reform' })).toBeTruthy();
  const topicSelect = screen.getByRole('combobox', { name: 'Forecast topic' }) as HTMLSelectElement;
  expect(topicSelect.value).toBe('immigration');
  expect(screen.getAllByText('Agenda topic: Immigration')).toHaveLength(1);
  expect(await screen.findByRole('heading', { name: 'No open WeThePeople Immigration forecasts yet' })).toBeTruthy();
  await waitFor(() => {
    const urls = fetchMock.mock.calls.map(([url]) => String(url));
    expect(urls.some((url) => url.includes('/forecasts?issue_slug=immigration'))).toBe(true);
    expect(urls.some((url) => url.includes('/forecasts/external') && url.includes('issue_slug=immigration'))).toBe(true);
  });

  fireEvent.change(topicSelect, { target: { value: 'health-care-reform' } });
  expect(await screen.findByRole('heading', { name: 'Health Care Reform forecasts' })).toBeTruthy();
  await waitFor(() => {
    const urls = fetchMock.mock.calls.map(([url]) => String(url));
    expect(urls.some((url) => url.includes('issue_slug=health-care-reform'))).toBe(true);
  });
});

it('lets a signed-in user submit a structured community forecast for review', async () => {
  auth.isAuthenticated = true;
  const baseFetch = forecastFetch();
  const fetchMock = vi.fn((urlValue: string, init?: RequestInit) => {
    const url = String(urlValue);
    if (url.includes('/forecasts/community/similar')) {
      return Promise.resolve({ ok: true, json: async () => ({ items: [] }) });
    }
    if (url.endsWith('/forecasts/community') && init?.method === 'POST') {
      return Promise.resolve({ ok: true, json: async () => ({ id: 99, status: 'pending', question: 'Will Maryland enact a statewide privacy law before 2028?', message: 'Your forecast was submitted for review.' }) });
    }
    return baseFetch(urlValue, init);
  });
  vi.stubGlobal('fetch', fetchMock);
  render(<MemoryRouter><ForecastDiscoveryPage /></MemoryRouter>);

  fireEvent.click(await screen.findByRole('button', { name: 'Submit a Forecast' }));
  fireEvent.change(screen.getByLabelText('Yes or No question'), { target: { value: 'Will Maryland enact a statewide privacy law before 2028?' } });
  fireEvent.change(screen.getByLabelText('Agenda topic'), { target: { value: 'economy' } });
  fireEvent.change(screen.getByLabelText('Exactly what makes the answer Yes?'), { target: { value: 'Resolves Yes if the official state website records the law as enacted before the stated deadline.' } });
  fireEvent.change(screen.getByLabelText('Authoritative resolution source'), { target: { value: 'https://mgaleg.maryland.gov/' } });
  await waitFor(() => expect(fetchMock).toHaveBeenCalledWith(expect.stringContaining('/forecasts/community/similar'), expect.anything()));
  fireEvent.click(screen.getByRole('button', { name: 'Submit for review' }));

  expect(await screen.findByRole('heading', { name: 'Submitted for review' })).toBeTruthy();
  expect(fetchMock).toHaveBeenCalledWith(expect.stringMatching(/\/forecasts\/community$/), expect.objectContaining({ method: 'POST' }));
});





