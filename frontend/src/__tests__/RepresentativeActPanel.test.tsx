import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import RepresentativeActPanel from '../components/RepresentativeActPanel'

vi.mock('../contexts/AuthContext', () => ({ useAuth: () => ({ isAuthenticated: false }) }))

describe('RepresentativeActPanel', () => {
  beforeEach(() => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({
        representative: { person_id: 'rep-example', display_name: 'Representative Example', chamber: 'house', state: 'MD', party: 'I' },
        contacts: [{ id: 1, office_type: 'district', label: 'District office', phone: '301-555-0100', contact_url: null, address: null, source: { publisher: 'U.S. House', url: 'https://example.house.gov/contact' }, verification_status: 'verified', retrieved_at: '2026-08-15T00:00:00Z', verified_at: '2026-08-15T00:00:00Z' }, { id: 2, office_type: 'contact_form', label: 'Official contact form', phone: null, contact_url: 'https://example.house.gov/contact', address: null, source: { publisher: 'U.S. House', url: 'https://example.house.gov/contact' }, verification_status: 'verified', retrieved_at: '2026-08-15T00:00:00Z', verified_at: '2026-08-15T00:00:00Z' }, { id: 3, office_type: 'meeting_request', label: 'Official meeting request', phone: null, contact_url: 'https://example.house.gov/schedule', address: null, source: { publisher: 'U.S. House', url: 'https://example.house.gov/schedule' }, verification_status: 'verified', retrieved_at: '2026-08-15T00:00:00Z', verified_at: '2026-08-15T00:00:00Z' }],
        fallback: { label: 'U.S. Capitol Switchboard', phone: '202-224-3121', official_directory: { label: 'Official House member page', url: 'https://clerk.house.gov/Members/E000001', publisher: 'Office of the Clerk, U.S. House of Representatives' }, source: { publisher: 'U.S. Senate', url: 'https://www.senate.gov/senators/senators-contact.htm' } },
        message_policy: { auto_send: false, delivery_claimed: false, instructions: 'Review and submit it yourself.' },
      }),
    }))
  })

  it('shows verified public contact routes and never claims to send the message', async () => {
    render(<MemoryRouter><RepresentativeActPanel personId="rep-example" displayName="Representative Example" issueSlug="housing-rent" /></MemoryRouter>)
    fireEvent.click(screen.getByRole('button', { name: 'ACT: contact office' }))
    const dialog = await screen.findByRole('dialog', { name: 'Contact Representative Example' })
    expect(dialog.classList.contains('h-[100dvh]')).toBe(true)
    expect(dialog.classList.contains('overflow-hidden')).toBe(true)
    const scrollRegion = screen.getByTestId('representative-contact-scroll')
    expect(scrollRegion.classList.contains('overflow-y-auto')).toBe(true)
    expect(scrollRegion.classList.contains('overscroll-contain')).toBe(true)
    expect(document.body.style.overflow).toBe('hidden')
    expect(screen.getByRole('link', { name: /District office/ }).getAttribute('href')).toBe('tel:301-555-0100')
    expect(screen.getByRole('link', { name: /U.S. Capitol Switchboard/ }).getAttribute('href')).toBe('tel:202-224-3121')
    const messageLink = screen.getByRole('link', { name: /Send official message/ })
    expect(messageLink.getAttribute('href')).toBe('https://example.house.gov/contact')
    expect(messageLink.getAttribute('target')).toBe('_blank')
    expect(messageLink.getAttribute('rel')).toContain('noreferrer')
    const meetingLink = screen.getByRole('link', { name: /Request a meeting/ })
    expect(meetingLink.getAttribute('href')).toBe('https://example.house.gov/schedule')
    expect(meetingLink.getAttribute('target')).toBe('_blank')
    expect(meetingLink.getAttribute('rel')).toContain('noreferrer')
    expect(screen.getByDisplayValue(/housing rent/)).toBeTruthy()
    expect(screen.getByText(/never sends messages or places calls/i)).toBeTruthy()
    await waitFor(() => expect(fetch).toHaveBeenCalledTimes(1))
    fireEvent.click(screen.getByRole('button', { name: 'Close ACT panel' }))
    await waitFor(() => expect(document.body.style.overflow).toBe(''))
  })

  it('always provides an official online office route when a direct contact form is not loaded', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({
        representative: { person_id: 'rep-example', display_name: 'Representative Example', chamber: 'house', state: 'MD', party: 'I' },
        contacts: [],
        fallback: { label: 'U.S. Capitol Switchboard', phone: '202-224-3121', official_directory: { label: 'Official House member page', url: 'https://clerk.house.gov/Members/E000001', publisher: 'Office of the Clerk, U.S. House of Representatives' }, source: { publisher: 'U.S. Senate', url: 'https://www.senate.gov/senators/senators-contact.htm' } },
        message_policy: { auto_send: false, delivery_claimed: false, instructions: 'Review and submit it yourself.' },
      }),
    }))

    render(<MemoryRouter><RepresentativeActPanel personId="rep-example" displayName="Representative Example" /></MemoryRouter>)
    fireEvent.click(screen.getByRole('button', { name: 'ACT: contact office' }))

    const officialPage = await screen.findByRole('link', { name: /Official House member page/ })
    expect(officialPage.getAttribute('href')).toBe('https://clerk.house.gov/Members/E000001')
    expect(officialPage.getAttribute('target')).toBe('_blank')
  })

  it('preserves bill and issue context in every contact-office action', async () => {
    render(<MemoryRouter><RepresentativeActPanel
      personId="rep-example"
      displayName="Representative Example"
      issueSlug="immigration"
      billContext={{
        issueSlug: 'immigration',
        billId: 'hr1158-119',
        billNumber: 'H.R. 1158',
        billTitle: 'Unaccompanied Children Protection and Accountability Act',
      }}
    /></MemoryRouter>)
    fireEvent.click(screen.getByRole('button', { name: 'ACT: contact office' }))

    expect(await screen.findByLabelText('Bill contact context')).toBeTruthy()
    expect(screen.getByText('H.R. 1158 - Unaccompanied Children Protection and Accountability Act')).toBeTruthy()
    expect(screen.getByText(/From the immigration issue guide/)).toBeTruthy()
    expect(screen.getByRole('link', { name: 'View bill' }).getAttribute('href')).toBe('/politics/bill/hr1158-119')
    expect(screen.getByRole('link', { name: 'View issue guide' }).getAttribute('href')).toBe('/issues/immigration#legislation')
    expect(screen.getByDisplayValue(/I am a constituent writing about H.R. 1158/)).toBeTruthy()
  })

  it('preserves the exact system-event context for representative cards without a bill', async () => {
    render(<MemoryRouter><RepresentativeActPanel
      personId="rep-example"
      displayName="Representative Example"
      issueSlug="the-economy"
      activityContext={{
        id: 'promise-evidence:test',
        label: 'Promise tracker update',
        title: 'New evidence added for: Building an economy that works for families',
        path: '/promises/rep-example/42',
      }}
      buttonLabel="Contact office"
      buttonVariant="compact"
    /></MemoryRouter>)
    fireEvent.click(screen.getByRole('button', { name: 'Contact office' }))

    expect(await screen.findByLabelText('Representative action context')).toBeTruthy()
    expect(screen.getByText('Promise tracker update')).toBeTruthy()
    expect(screen.getByText('New evidence added for: Building an economy that works for families')).toBeTruthy()
    expect(screen.getByRole('link', { name: 'View update' }).getAttribute('href')).toBe('/promises/rep-example/42')
    expect(screen.getByRole('link', { name: 'View issue guide' }).getAttribute('href')).toBe('/issues/the-economy')
    expect(screen.getByDisplayValue(/I am a constituent writing about New evidence added for: Building an economy that works for families/)).toBeTruthy()
  })
})


