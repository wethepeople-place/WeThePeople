import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import ActHubPage from '../pages/ActHubPage'
import NewPetitionPage from '../pages/NewPetitionPage'

const { fetchPetitionsMock } = vi.hoisted(() => ({ fetchPetitionsMock: vi.fn() }))

vi.mock('../api/civic', () => ({
  fetchPetitions: fetchPetitionsMock,
}))
vi.mock('../api/issues', () => ({ fetchIssueAgenda: async () => ({ items: [] }) }))
vi.mock('../contexts/AuthContext', () => ({ useAuth: () => ({ user: { email_verified: true }, loading: false }) }))

describe('ActHubPage', () => {
  beforeEach(() => {
    fetchPetitionsMock.mockReset()
    fetchPetitionsMock.mockResolvedValue({ enabled: true, total: 0, items: [] })
  })

  afterEach(() => {
    cleanup()
    window.history.replaceState({}, '', '/')
  })

  it('offers supported action destinations and keeps unfinished community features hidden', () => {
    render(<MemoryRouter><ActHubPage /></MemoryRouter>)
    expect(screen.getByRole('heading', { name: 'ACT' })).toBeTruthy()
    expect(screen.getByText((_, element) => element?.tagName === 'P' && element.textContent === "Don\u2019t like what politicians decide? Change who gets to decide.")).toBeTruthy()
    expect(screen.getByText('Change who gets to decide.').className).toContain('text-[#F2B84B]')
    expect(screen.getByText("If their agenda doesn\u2019t align with yours, vote them out.")).toBeTruthy()
    expect(screen.getByRole('link', { name: 'Run for Office' }).getAttribute('href')).toBe('/run-for-office')
    expect(screen.getByRole('img', { name: /Cartoon of a pompous politician/ }).getAttribute('src')).toBe('/images/act-politician-cartoon.png')
    expect(screen.getByTitle('Step 1: Contact my representatives').getAttribute('src')).toBe('/politics/find-rep?embed=1&local=1')
    expect(screen.getByRole('heading', { name: 'Find my representatives' })).toBeTruthy()
    expect(screen.getByTitle('Step 2: See my next election').getAttribute('src')).toBe('/elections?embed=1')
    expect(screen.getByRole('link', { name: /Next: plan my vote/ }).getAttribute('href')).toBe('#act-option-vote')
    const actionPath = screen.getByRole('navigation', { name: 'Your two-step action path' })
    expect(actionPath.className).toContain('grid-cols-2')
    expect(screen.getByRole('link', { name: 'Representation: Find my officials' }).getAttribute('href')).toBe('#act-option-reps')
    expect(screen.getByRole('link', { name: 'Elections: Plan my vote' }).getAttribute('href')).toBe('#act-option-vote')
    expect(screen.queryByRole('heading', { name: 'Choose what you want to do' })).toBeNull()
    expect(screen.queryByText('Start here')).toBeNull()
    expect(screen.queryByText('Next step')).toBeNull()
    expect(screen.queryByText('Step 1 of 2 \u00B7 Representation')).toBeNull()
    expect(screen.queryByText('Step 2 of 2 \u00B7 Elections')).toBeNull()
    expect(screen.queryByText('Find everyone who represents me')).toBeNull()
    expect(screen.queryByText('See my next election')).toBeNull()
    expect(screen.getByTitle('Step 1: Contact my representatives').getAttribute('style')).toContain('height: 520px')
    expect(screen.queryByText('Action Circles')).toBeNull()
    expect(screen.queryByText('Activities')).toBeNull()
    expect(screen.queryByText('About future legal pathways')).toBeNull()
    expect(screen.queryByText(/Explore civic forecasts/)).toBeNull()
    expect(screen.getByRole('heading', { name: 'Community petitions' })).toBeTruthy()
    expect(screen.getByRole('textbox', { name: 'Search petitions' })).toBeTruthy()
    expect(screen.queryByText('Name one clear action.')).toBeNull()
    expect(screen.getByRole('link', { name: 'Create petition' }).getAttribute('href')).toBe('/act/petitions/new')
    expect(fetchPetitionsMock).not.toHaveBeenCalled()
  })

  it('opens guided and manual petition setup without a search for a signed-in user', async () => {
    render(<MemoryRouter initialEntries={['/act']}>
      <Routes>
        <Route path="/act" element={<ActHubPage />} />
        <Route path="/act/petitions/new" element={<NewPetitionPage />} />
      </Routes>
    </MemoryRouter>)

    fireEvent.click(screen.getByRole('link', { name: 'Create petition' }))
    expect(await screen.findByRole('button', { name: 'Analyze my idea' })).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'I prefer to write it myself' }))
    expect(screen.getByRole('button', { name: 'Submit for review' })).toBeTruthy()
    expect(fetchPetitionsMock).not.toHaveBeenCalled()
  })

  it('keeps the creation form accessible with its topic when search fails', async () => {
    fetchPetitionsMock.mockRejectedValueOnce(new Error('Search unavailable'))
    render(<MemoryRouter initialEntries={['/act?topic=housing&q=Housing']}><ActHubPage /></MemoryRouter>)

    expect((await screen.findByRole('alert')).textContent).toBe('Search unavailable')
    expect(screen.getByRole('link', { name: 'Create petition' }).getAttribute('href'))
      .toBe('/act/petitions/new?topic=housing&q=Housing')
  })

  it('retries an unchanged search after a timeout', async () => {
    Element.prototype.scrollIntoView = vi.fn()
    fetchPetitionsMock.mockRejectedValueOnce(new Error('The request timed out. Please try again.'))
    render(<MemoryRouter initialEntries={['/act?q=Climate%20%26%20Environment#act-option-petitions']}><ActHubPage /></MemoryRouter>)
    await screen.findByRole('alert')
    fireEvent.click(screen.getByRole('button', { name: 'Search petitions' }))
    expect(await screen.findByText('No matching petitions found')).toBeTruthy()
    expect(fetchPetitionsMock).toHaveBeenCalledTimes(2)
    expect(fetchPetitionsMock).toHaveBeenLastCalledWith({ q: 'Climate & Environment' }, expect.any(AbortSignal))
  })

  it('scrolls direct voting links to the plan-my-vote section', () => {
    const scrollIntoView = vi.fn()
    Element.prototype.scrollIntoView = scrollIntoView

    render(<MemoryRouter initialEntries={['/act#act-option-vote']}><ActHubPage /></MemoryRouter>)

    expect(scrollIntoView).toHaveBeenCalledWith({ block: 'start' })
  })

  it('searches the feed topic inside the ACT petition section', async () => {
    render(<MemoryRouter initialEntries={['/act?topic=hemp-cannabis&q=Hemp+%26+Cannabis#act-option-petitions']}><ActHubPage /></MemoryRouter>)

    expect((screen.getByRole('textbox', { name: 'Search petitions' }) as HTMLInputElement).value).toBe('Hemp & Cannabis')
    await waitFor(() => expect(fetchPetitionsMock).toHaveBeenCalledWith({ issue_slug: 'hemp-cannabis' }, expect.any(AbortSignal)))
    expect(await screen.findByText('No matching petitions found')).toBeTruthy()
    expect(screen.getByText('No match found')).toBeTruthy()
    expect(screen.getByText('Name one clear action.')).toBeTruthy()
    expect((await screen.findByRole('link', { name: 'Start a Hemp & Cannabis petition' })).getAttribute('href'))
      .toBe('/act/petitions/new?topic=hemp-cannabis&q=Hemp+%26+Cannabis')
  })

  it('shows matching petitions before offering a different petition', async () => {
    fetchPetitionsMock.mockResolvedValueOnce({
      enabled: true,
      total: 1,
      items: [{
        id: 12,
        title: 'Immediately reverse the hemp ban',
        summary: 'Ask Congress to reverse the hemp ban.',
        target_name: 'United States Congress',
        scope: 'federal',
        geography: null,
        status: 'open',
        signature_count: 120,
        signature_goal: 1000,
      }],
    })

    render(<MemoryRouter initialEntries={['/act?q=hemp#act-option-petitions']}><ActHubPage /></MemoryRouter>)

    expect(await screen.findByText('Matching petitions')).toBeTruthy()
    const petitionLink = screen.getByRole('link', { name: 'Immediately reverse the hemp ban' })
    const createLink = screen.getByRole('link', { name: 'Start a different petition' })
    expect(Boolean(petitionLink.compareDocumentPosition(createLink) & Node.DOCUMENT_POSITION_FOLLOWING)).toBe(true)
    expect(screen.getByText('Name one clear action.')).toBeTruthy()
  })

})


