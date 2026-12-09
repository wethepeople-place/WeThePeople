import { fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import RunForOfficePage from '../pages/RunForOfficePage'

describe('RunForOfficePage', () => {
  beforeEach(() => localStorage.clear())

  it('prefills a saved Maryland profile ZIP', () => {
    localStorage.setItem('wtp_profile_zip', '21136')
    render(<MemoryRouter><RunForOfficePage /></MemoryRouter>)

    expect((screen.getByLabelText('Maryland ZIP code') as HTMLInputElement).value).toBe('21136')
  })

  it('requires a Maryland ZIP and county before showing recommendations', () => {
    render(<MemoryRouter><RunForOfficePage /></MemoryRouter>)

    fireEvent.change(screen.getByLabelText('Maryland ZIP code'), { target: { value: '10001' } })
    fireEvent.click(screen.getByRole('button', { name: /Show offices I can run for/ }))

    expect(screen.getByRole('alert').textContent).toContain('Maryland ZIP code')
    expect(screen.queryByRole('heading', { name: 'Recommended Maryland offices' })).toBeNull()
  })

  it('matches a Maryland resident to offices and builds a sourced checklist', () => {
    Element.prototype.scrollIntoView = vi.fn()
    render(<MemoryRouter><RunForOfficePage /></MemoryRouter>)

    fireEvent.change(screen.getByLabelText('Maryland ZIP code'), { target: { value: '21136' } })
    fireEvent.change(screen.getByLabelText('County or Baltimore City'), { target: { value: 'Baltimore County' } })
    fireEvent.click(screen.getByLabelText('Part-time / community'))
    fireEvent.click(screen.getByRole('button', { name: /Show offices I can run for/ }))

    expect(screen.getByRole('heading', { name: 'Recommended Maryland offices' })).toBeTruthy()
    expect(screen.getByRole('heading', { name: 'Board of Education' })).toBeTruthy()
    expect(screen.queryByRole('heading', { name: 'U.S. Senate' })).toBeNull()

    fireEvent.click(screen.getByRole('button', { name: 'Build my plan for Board of Education' }))

    expect(screen.getByRole('heading', { name: 'Run for Board of Education' })).toBeTruthy()
    expect(screen.getByText(/Confirm the exact Board of Education district for ZIP 21136/)).toBeTruthy()
    expect(screen.getByRole('link', { name: /Maryland candidacy guide/ }).getAttribute('href')).toBe('https://elections.maryland.gov/candidacy/')
  })
})

