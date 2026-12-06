import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'

import ActHubPage from '../pages/ActHubPage'

describe('ActHubPage', () => {
  afterEach(() => window.history.replaceState({}, '', '/'))

  it('offers supported action destinations and keeps unfinished community features hidden', () => {
    render(<MemoryRouter><ActHubPage /></MemoryRouter>)
    expect(screen.getByRole('heading', { name: 'ACT' })).toBeTruthy()
    expect(screen.getByText((_, element) => element?.tagName === 'P' && element.textContent === "Don\u2019t like what politicians decide? Change who gets to decide.")).toBeTruthy()
    expect(screen.getByText('Change who gets to decide.').className).toContain('text-[#F2B84B]')
    expect(screen.getByText("If their agenda doesn\u2019t align with yours, vote them out.")).toBeTruthy()
    const heroImage = screen.getByRole('img', { name: /Texas Lieutenant Governor Dan Patrick/ })
    expect(heroImage.getAttribute('src')).toBe('/images/act-dan-patrick-thc-june-2025.png')
    expect(heroImage.className).toContain('object-contain')
    expect(heroImage.className).toContain('sm:object-cover')
    expect(screen.getByTitle('Step 1: Plan my vote').getAttribute('src')).toBe('/elections?embed=1')
    expect(screen.getByTitle('Step 2: Contact my representatives').getAttribute('src')).toBe('/politics/find-rep?embed=1')
    expect(screen.getByRole('link', { name: /Next: contact your representatives/ }).getAttribute('href')).toBe('#act-option-reps')
    expect(screen.queryByRole('navigation', { name: 'Your two-step action path' })).toBeNull()
    expect(screen.queryByRole('heading', { name: 'Choose what you want to do' })).toBeNull()
    expect(screen.queryByText('Start here')).toBeNull()
    expect(screen.queryByText('Next step')).toBeNull()
    expect(screen.getByText('Step 1 of 2 \u00B7 Voting')).toBeTruthy()
    expect(screen.getByText('Step 2 of 2 \u00B7 Representation')).toBeTruthy()
    expect(screen.getByTitle('Step 1: Plan my vote').getAttribute('style')).toContain('height: 560px')
    expect(screen.queryByText('Action Circles')).toBeNull()
    expect(screen.queryByText('Activities')).toBeNull()
    expect(screen.queryByText('About future legal pathways')).toBeNull()
    expect(screen.queryByText(/Explore civic forecasts/)).toBeNull()
  })

  it('scrolls direct voting links to the plan-my-vote section', () => {
    const scrollIntoView = vi.fn()
    window.history.replaceState({}, '', '/act#act-option-vote')
    Element.prototype.scrollIntoView = scrollIntoView

    render(<MemoryRouter><ActHubPage /></MemoryRouter>)

    expect(scrollIntoView).toHaveBeenCalledWith({ block: 'start' })
  })
})

