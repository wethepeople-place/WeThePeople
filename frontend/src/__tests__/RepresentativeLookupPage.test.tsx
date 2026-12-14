import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';

import RepresentativeLookupPage from '../pages/RepresentativeLookupPage';

vi.mock('../components/SectorHeader', () => ({ PoliticsSectorHeader: () => null }));
vi.mock('../contexts/AuthContext', () => ({ useAuth: () => ({ isAuthenticated: false }) }));

describe('RepresentativeLookupPage coverage state', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    window.sessionStorage.clear();
    window.localStorage.clear();
  });

  it('does not call a valid ZIP invalid when tracked state data is absent', async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      json: async () => ({ zip_code: '21136', state: 'MD', representatives: [] }),
    });
    vi.stubGlobal('fetch', fetchMock);

    render(<MemoryRouter initialEntries={['/politics/find-rep?issue=housing-rent']}><RepresentativeLookupPage /></MemoryRouter>);
    fireEvent.change(screen.getByPlaceholderText(/Enter your zip code/), { target: { value: '21136' } });
    fireEvent.click(screen.getByRole('button', { name: /look up/i }));

    await waitFor(() => expect(screen.getByText('Representative data is not yet available here')).toBeTruthy());
    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining('/lookup/21136'),
      expect.objectContaining({ cache: 'no-store', signal: expect.any(AbortSignal) }),
    );
    expect(screen.getByText(/resolves to MD/)).toBeTruthy();
    expect(screen.queryByText(/Please check the zip code/)).toBeNull();
    expect(screen.getByRole('link', { name: 'Official House lookup' }).getAttribute('href')).toBe('https://ziplook.house.gov/htbin/findrep_house?ZIP=21136');
    expect(screen.getByRole('link', { name: 'Official Senate lookup' }).getAttribute('href')).toBe('https://www.senate.gov/senators/senators-contact.htm?State=MD');
    expect(screen.queryByLabelText('Selected bill')).toBeNull();
  });

  it('pre-fills the profile ZIP in the standalone full-government lookup', () => {
    window.localStorage.setItem('wtp_profile_zip', '21136');
    const fetchMock = vi.fn();
    vi.stubGlobal('fetch', fetchMock);

    render(<MemoryRouter initialEntries={['/politics/find-rep']}><RepresentativeLookupPage /></MemoryRouter>);

    expect(screen.getByRole('heading', { name: 'Find every official who represents this address' })).toBeTruthy();
    expect((screen.getByLabelText('ZIP') as HTMLInputElement).value).toBe('21136');
    expect(screen.queryByPlaceholderText(/Enter your zip code/)).toBeNull();
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it('shows local and state officials before Congress on the standalone Find Rep page', async () => {
    const fetchMock = vi.fn().mockImplementation((input: string) => {
      if (String(input).includes('/lookup/address')) {
        return Promise.resolve({
          ok: true,
          status: 200,
          json: async () => ({
            jurisdiction: { state: 'MD', zip_code: '21136' },
            officials: [],
            groups: {
              county_city: [{ id: 'cicero:county', display_name: 'Jordan County', title: 'County Executive', party: 'Independent', group: 'county_city', government_level: 'local', district: { label: 'Baltimore County' }, contacts: { phone: '(410) 555-0100', office_url: 'https://example.gov/county' } }],
              school: [{ id: 'cicero:school', display_name: 'Taylor Schools', title: 'School Board Member', group: 'school', government_level: 'local', district: { label: 'District 4' }, contacts: { email: 'schools@example.gov' } }],
              statewide: [{ id: 'cicero:governor', display_name: 'Morgan Maryland', title: 'Governor', party: 'D', group: 'statewide', government_level: 'state', contacts: { contact_url: 'https://example.gov/governor' } }],
              state_legislature: [{ id: 'cicero:senator', display_name: 'Casey Senate', title: 'State Senator', party: 'R', group: 'state_legislature', government_level: 'state', district: { label: 'District 7' }, contacts: { phone: '410-555-0110' } }],
              judicial: [{ id: 'cicero:judge', display_name: 'Jamie Justice', title: 'Circuit Court Judge', group: 'judicial', government_level: 'local', district: { label: 'Third Judicial Circuit' }, contacts: { office_url: 'https://example.gov/court' } }],
              other: [{ id: 'cicero:special', display_name: 'Robin District', title: 'Conservation Supervisor', group: 'other', government_level: 'local', district: { label: 'Conservation District' }, contacts: {} }],
            },
            privacy: { raw_address_stored: false, raw_address_logged: false },
          }),
        });
      }
      if (String(input).includes('/civic/promises')) return Promise.resolve({ ok: true, status: 200, json: async () => ({ total: 0, items: [] }) });
      return Promise.resolve({
        ok: true,
        status: 200,
        json: async () => ({
          zip_code: '21136', state: 'MD', district_resolution_required: false,
          representatives: [{ person_id: 'h001052', name: 'Federal Representative', party: 'D', chamber: 'house', state: 'MD', district: '2' }],
        }),
      });
    });
    vi.stubGlobal('fetch', fetchMock);

    render(<MemoryRouter initialEntries={['/politics/find-rep']}><RepresentativeLookupPage /></MemoryRouter>);
    fireEvent.change(screen.getByPlaceholderText('123 Main Street'), { target: { value: '123 Main Street' } });
    fireEvent.change(screen.getByPlaceholderText('City'), { target: { value: 'Reisterstown' } });
    fireEvent.change(screen.getByPlaceholderText('MD'), { target: { value: 'MD' } });
    fireEvent.change(screen.getByPlaceholderText('21136'), { target: { value: '21136' } });
    fireEvent.click(screen.getByRole('button', { name: 'Find my officials' }));

    expect(await screen.findByRole('heading', { name: 'County and city government' })).toBeTruthy();
    expect(screen.getByRole('heading', { name: 'School-board offices' })).toBeTruthy();
    expect(screen.getByRole('heading', { name: 'State executive offices' })).toBeTruthy();
    expect(screen.getByRole('heading', { name: 'State legislature' })).toBeTruthy();
    expect(screen.getByRole('heading', { name: 'Judicial offices' })).toBeTruthy();
    expect(screen.getByRole('heading', { name: 'Other elected offices' })).toBeTruthy();
    expect(screen.getByRole('heading', { name: 'Members of Congress' })).toBeTruthy();
    const countyHeading = screen.getByRole('heading', { name: 'County and city government' });
    const stateHeading = screen.getByRole('heading', { name: 'State executive offices' });
    expect(Boolean(countyHeading.compareDocumentPosition(stateHeading) & Node.DOCUMENT_POSITION_FOLLOWING)).toBe(true);
    expect(screen.getByRole('article', { name: 'County Executive: Jordan County' })).toBeTruthy();
    expect(screen.getAllByRole('link', { name: 'Call office' }).some((link) => link.getAttribute('href') === 'tel:4105550100')).toBe(true);
    expect(screen.getByRole('link', { name: 'Email' }).getAttribute('href')).toBe('mailto:schools@example.gov');
    expect(screen.getAllByRole('link', { name: 'Official profile' })[0].getAttribute('target')).toBe('_blank');
    expect(screen.getAllByRole('link', { name: 'View profile' })).toHaveLength(6);
    expect(screen.getAllByRole('link', { name: 'View profile' })[0].getAttribute('href')).toBe('/politics/officials/cicero%3Acounty');
    expect(screen.getByText(/raw address is used for this lookup but is not stored or logged/i)).toBeTruthy();
    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining('/lookup/address'),
      expect.objectContaining({
        method: 'POST',
        cache: 'no-store',
        body: JSON.stringify({ street: '123 Main Street', city: 'Reisterstown', state: 'MD', zip_code: '21136' }),
      }),
    );
  });

  it('auto-searches a journey ZIP, renders bill context, and prioritizes the bill chamber', async () => {
    const fetchMock = vi.fn().mockImplementation((input: string) => {
      if (String(input).includes('/civic/promises')) return Promise.resolve({ ok: true, json: async () => ({ total: 0, items: [] }) });
      return Promise.resolve({
        ok: true,
        status: 200,
        json: async () => ({
          zip_code: '21136', state: 'MD', district_resolution_required: false,
          representatives: [
            { person_id: 'a000382', name: 'Angela D. Alsobrooks', party: 'D', chamber: 'senate', state: 'MD', district: null },
            { person_id: 'v000128', name: 'Chris Van Hollen', party: 'D', chamber: 'senate', state: 'MD', district: null },
            {
              person_id: 'h001052', name: 'House Representative', party: 'R', chamber: 'house', state: 'MD', district: '2',
              votes: [{ question: 'On Passage', bill_title: 'Unaccompanied Children Protection and Accountability Act', vote_date: '2026-11-20', result: 'Passed', position: 'Yea', related_bill: 'H.R. 1158', source_url: 'https://www.congress.gov/vote/test', source_name: 'Congress.gov' }],
            },
          ],
        }),
      });
    });
    vi.stubGlobal('fetch', fetchMock);

    render(<MemoryRouter initialEntries={['/politics/find-rep?issue=immigration&bill_id=hr1158-119&bill_number=H.R.+1158&bill_title=Unaccompanied+Children+Protection+and+Accountability+Act&zip=21136']}><RepresentativeLookupPage /></MemoryRouter>);

    expect(await screen.findByRole('heading', { name: /Contact your representatives about H\.R\. 1158 .* Unaccompanied Children Protection and Accountability Act\./ })).toBeTruthy();
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining('/lookup/21136'),
      expect.objectContaining({ cache: 'no-store', signal: expect.any(AbortSignal) }),
    ));
    expect(screen.getByText(/Using ZIP/).textContent).toContain('21136');
    expect(screen.queryByPlaceholderText(/Enter your zip code/)).toBeNull();
    const cards = await screen.findAllByRole('article', { name: /about H\.R\. 1158/ });
    expect(cards).toHaveLength(3);
    expect(cards[0].textContent).toContain('House Representative');
    expect(cards[0].textContent).toContain('U.S. House · MD District 2');
    expect(cards[0].textContent).toContain('Recorded position on H.R. 1158');
    expect(cards[0].textContent).toContain('Yea');
    expect(screen.getAllByRole('button', { name: 'ACT: contact office' })).toHaveLength(3);
    expect(screen.getAllByRole('link', { name: 'Full profile' })).toHaveLength(3);
    expect(screen.queryByRole('navigation', { name: 'Representative action steps' })).toBeNull();
    expect(screen.queryByText('What they did-and what comes next')).toBeNull();
    expect(screen.queryByText('Money & oversight')).toBeNull();
    expect(screen.queryByText('Next-election outlook')).toBeNull();
    expect(screen.getAllByText('Angela D. Alsobrooks').length).toBeGreaterThan(0);
    expect(screen.getAllByText('Chris Van Hollen').length).toBeGreaterThan(0);
    const stateDataLink = screen.getByRole('link', { name: 'State data' });
    expect(Boolean(cards[2].compareDocumentPosition(stateDataLink) & Node.DOCUMENT_POSITION_FOLLOWING)).toBe(true);
    expect(fetchMock.mock.calls.filter(([url]) => String(url).includes('/civic/promises'))).toHaveLength(0);
  });

  it('shows senators and requests an address when a ZIP crosses House districts', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      json: async () => ({
        zip_code: '21208',
        state: 'MD',
        district_resolution_required: true,
        representatives: [
          {
            person_id: 'a000382', name: 'Angela D. Alsobrooks', party: 'D', chamber: 'senate', state: 'MD', district: null,
            bioguide_id: 'A000382',
            votes: [{ question: 'On Passage', vote_date: '2026-10-10', result: 'Passed', position: 'Yea', related_bill: 'S123', source_url: 'https://www.congress.gov/vote/1', source_name: 'Congress.gov' }],
            bills: [{ bill_id: 's123-119', role: 'sponsor', title: 'A sourced test bill', policy_area: 'Housing', status: 'introduced', latest_action: 'Introduced', latest_action_date: '2026-10-01', source_url: 'https://www.congress.gov/bill/119th-congress/senate-bill/123', source_name: 'Congress.gov' }],
            election_forecasts: [{ id: 1, question: 'Who will win?', candidate_option: { key: 'angela', label: 'Angela D. Alsobrooks' }, closes_at: '2028-11-07', source_url: 'https://elections.maryland.gov', source_name: 'Official election source', forecast_url: '/forecasts' }],
          },
          { person_id: 'v000128', name: 'Chris Van Hollen', party: 'D', chamber: 'senate', state: 'MD', district: null, bioguide_id: 'V000128' },
        ],
      }),
    }));

    render(<MemoryRouter initialEntries={['/politics/find-rep?embed=1']}><RepresentativeLookupPage /></MemoryRouter>);
    fireEvent.change(screen.getByPlaceholderText(/Enter your zip code/), { target: { value: '21208' } });
    fireEvent.click(screen.getByRole('button', { name: /look up/i }));

    await waitFor(() => expect(screen.getAllByText('Angela D. Alsobrooks').length).toBeGreaterThan(0));
    expect(screen.getAllByRole('img', { name: 'Official portrait of Angela D. Alsobrooks' })[0].getAttribute('src')).toBe('https://unitedstates.github.io/images/congress/225x275/A000382.jpg');
    expect(screen.getByRole('navigation', { name: 'Representative action steps' })).toBeTruthy();
    expect(screen.getByText('A representative')).toBeTruthy();
    expect(screen.getByText('Their public record')).toBeTruthy();
    expect(screen.getByText('Contact the office')).toBeTruthy();
    expect(screen.queryByRole('heading', { name: 'What do you think happens next?' })).toBeNull();
    expect(screen.getByRole('heading', { name: 'What do you think happens next for Angela D. Alsobrooks?' })).toBeTruthy();
    expect(screen.queryByRole('heading', { name: 'What do you think happens next for Chris Van Hollen?' })).toBeNull();
    expect(screen.getByRole('navigation', { name: 'Choose a representative' })).toBeTruthy();
    expect(screen.getAllByRole('button', { name: /Rep \d/ })).toHaveLength(2);
    expect(screen.getAllByRole('article', { name: /Candidate \d of 2:/ })).toHaveLength(1);
    expect(screen.getByText('Candidate 01 of 02')).toBeTruthy();
    expect(screen.queryByText('Candidate 02 of 02')).toBeNull();
    expect(screen.getAllByText('U.S. Senate � MD')).toHaveLength(1);
    expect(screen.getAllByText('Active member')).toHaveLength(1);
    expect(screen.getAllByRole('link', { name: 'Full public record' })[0].getAttribute('target')).toBe('_blank');
    expect(screen.getAllByRole('link', { name: /What happens next/ })[0].getAttribute('target')).toBe('_blank');
    expect(screen.getAllByLabelText('No sourced promises available')).toHaveLength(1);
    expect(screen.queryByRole('link', { name: /View .*promise/ })).toBeNull();
    expect(screen.getAllByText('Chris Van Hollen').length).toBeGreaterThan(0);
    expect(screen.getByText('House address needed')).toBeTruthy();
    expect(screen.getByText('On Passage')).toBeTruthy();
    expect(screen.getByText('This passage vote decided whether the chamber would approve the measure.')).toBeTruthy();
    expect(screen.getByText(/Angela D\. Alsobrooks voted Yea, supporting/)).toBeTruthy();
    expect(screen.getByText('Congress.gov source')).toBeTruthy();
    expect(screen.getAllByText('Connected records')).toHaveLength(1);
    await waitFor(() => expect(screen.getByText('A sourced test bill')).toBeTruthy());
    expect(screen.getByText('Who will win?')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: /Next representative Chris Van Hollen/ }));
    expect(screen.getByRole('heading', { name: 'What do you think happens next for Chris Van Hollen?' })).toBeTruthy();
    expect(screen.getByText('Candidate 02 of 02')).toBeTruthy();
    expect(screen.getByText(/No sourced forecast is published for Chris Van Hollen/)).toBeTruthy();
    expect(screen.getByRole('link', { name: 'Browse all forecasts' }).getAttribute('target')).toBe('_blank');
    expect(screen.getByRole('button', { name: /Back to first representative Angela D\. Alsobrooks/ })).toBeTruthy();
    expect(screen.getByRole('link', { name: /Enter your street address/ }).getAttribute('href')).toBe('https://ziplook.house.gov/htbin/findrep_house?ZIP=21208');
    expect(screen.queryByText('Representative data is not yet available here')).toBeNull();
  });

  it('never renders unrelated House members from a state-level fallback', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      json: async () => ({
        zip_code: '33131',
        state: 'FL',
        district_resolution_required: true,
        representatives: [
          { person_id: 'l000596', name: 'Anna Paulina Luna', party: 'R', chamber: 'house', state: 'FL', district: '13' },
          { person_id: 'house-two', name: 'Another Florida House Member', party: 'R', chamber: 'house', state: 'FL', district: '1' },
          { person_id: 's000770', name: 'Rick Scott', party: 'R', chamber: 'senate', state: 'FL', district: null },
          { person_id: 'm001242', name: 'Ashley Moody', party: 'R', chamber: 'senate', state: 'FL', district: null },
        ],
      }),
    }));

    render(<MemoryRouter initialEntries={['/politics/find-rep?issue=immigration&zip=33131']}><RepresentativeLookupPage /></MemoryRouter>);

    await waitFor(() => expect(screen.getAllByText('Rick Scott').length).toBeGreaterThan(0));
    expect(screen.getAllByText('Ashley Moody').length).toBeGreaterThan(0);
    expect(screen.queryByText('Anna Paulina Luna')).toBeNull();
    expect(screen.queryByText('Another Florida House Member')).toBeNull();
    expect(screen.getByText('2 representatives for 33131')).toBeTruthy();
    expect(screen.getByText('House address needed')).toBeTruthy();
    expect(screen.queryByText('State-level lookup')).toBeNull();
  });

  it('uses a private device cache and loads connected promises for every representative tab', async () => {
    const lookupPayload = {
      zip_code: '21136',
      state: 'MD',
      representatives: [
        { person_id: 'h001052', name: 'House Representative', party: 'R', chamber: 'house', state: 'MD', district: '2' },
        { person_id: 'a000382', name: 'Angela D. Alsobrooks', party: 'D', chamber: 'senate', state: 'MD', district: null },
      ],
    };
    const fetchMock = vi.fn().mockImplementation((input: string) => {
      if (String(input).includes('/civic/promises')) {
        const items = String(input).includes('person_id=h001052')
          ? [{ id: 321, person_id: 'h001052', title: 'Protect the Chesapeake Bay' }]
          : [];
        return Promise.resolve({ ok: true, json: async () => ({ total: items.length, items }) });
      }
      return Promise.resolve({ ok: true, status: 200, json: async () => lookupPayload });
    });
    vi.stubGlobal('fetch', fetchMock);

    const first = render(<MemoryRouter initialEntries={['/politics/find-rep?zip=21136']}><RepresentativeLookupPage /></MemoryRouter>);
    await screen.findByRole('heading', { name: 'What do you think happens next for House Representative?' });
    expect(screen.queryByRole('heading', { name: 'What do you think happens next for Angela D. Alsobrooks?' })).toBeNull();
    await waitFor(() => expect(fetchMock.mock.calls.filter(([url]) => String(url).includes('/civic/promises'))).toHaveLength(2));
    expect(screen.getByRole('link', { name: 'View 1 sourced promise' }).getAttribute('href')).toBe('/promises?search=House%20Representative');
    expect(screen.getByRole('link', { name: 'Protect the Chesapeake Bay' }).getAttribute('href')).toBe('/promises/h001052/321');
    expect(fetchMock.mock.calls.filter(([url]) => String(url).includes('/lookup/21136'))).toHaveLength(1);

    first.unmount();
    render(<MemoryRouter initialEntries={['/politics/find-rep?zip=21136']}><RepresentativeLookupPage /></MemoryRouter>);
    await screen.findByRole('heading', { name: 'What do you think happens next for House Representative?' });
    expect(fetchMock.mock.calls.filter(([url]) => String(url).includes('/lookup/21136'))).toHaveLength(1);
  });

  it('loads additional recent votes and links directly to the full vote record', async () => {
    const votes = Array.from({ length: 6 }, (_, index) => ({
      question: `Vote question ${index + 1}`,
      vote_date: `2026-11-${String(19 - index).padStart(2, '0')}`,
      result: 'Passed',
      position: index % 2 === 0 ? 'Yea' : 'Nay',
      related_bill: `HR${4400 + index}`,
      source_url: `https://www.congress.gov/vote/test-${index + 1}`,
      source_name: 'Congress.gov',
    }));
    const fetchMock = vi.fn().mockImplementation((input: string) => {
      if (String(input).includes('/civic/promises')) {
        return Promise.resolve({ ok: true, json: async () => ({ total: 0, items: [] }) });
      }
      return Promise.resolve({
        ok: true,
        status: 200,
        json: async () => ({
          zip_code: '21136',
          state: 'MD',
          representatives: [{
            person_id: 't000001',
            name: 'Test Representative',
            party: 'R',
            chamber: 'house',
            state: 'MD',
            district: '1',
            votes,
            bills: [],
          }],
        }),
      });
    });
    vi.stubGlobal('fetch', fetchMock);

    render(<MemoryRouter initialEntries={['/politics/find-rep?zip=21136']}><RepresentativeLookupPage /></MemoryRouter>);

    expect(await screen.findByText('Vote question 1')).toBeTruthy();
    expect(screen.getByText('3 of 6 recent roll calls')).toBeTruthy();
    expect(screen.queryByText('Vote question 4')).toBeNull();

    fireEvent.click(screen.getByRole('button', { name: 'Load 3 more votes' }));

    expect(await screen.findByText('Vote question 4')).toBeTruthy();
    expect(screen.getByText('6 of 6 recent roll calls')).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'Load 3 more votes' })).toBeNull();
    expect(screen.getByRole('link', { name: 'View all votes for Test Representative' }).getAttribute('href')).toBe('/politics/people/t000001?tab=votes');
  });


  it('recovers from a transient deployment network failure', async () => {
    let lookupCalls = 0;
    const fetchMock = vi.fn().mockImplementation((input: string) => {
      if (String(input).includes('/civic/promises')) {
        return Promise.resolve({ ok: true, status: 200, json: async () => ({ total: 0, items: [] }) });
      }
      lookupCalls += 1;
      if (lookupCalls === 1) return Promise.reject(new TypeError('Failed to fetch'));
      return Promise.resolve({
        ok: true,
        status: 200,
        json: async () => ({
          zip_code: '21136',
          state: 'MD',
          representatives: [
            { person_id: 'johnny_olszewski_jr', name: 'Johnny Olszewski, Jr.', party: 'D', chamber: 'house', state: 'MD', district: 2 },
          ],
        }),
      });
    });
    vi.stubGlobal('fetch', fetchMock);

    render(<MemoryRouter initialEntries={['/politics/find-rep?zip=21136']}><RepresentativeLookupPage /></MemoryRouter>);

    expect((await screen.findAllByText('Johnny Olszewski, Jr.')).length).toBeGreaterThan(0);
    expect(lookupCalls).toBe(2);
    expect(screen.queryByText(/Unable to load data/)).toBeNull();
  });

});


