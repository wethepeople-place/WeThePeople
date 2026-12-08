import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import AccountActivity from '../components/AccountActivity'

const auth = vi.hoisted(() => ({ authedFetch: vi.fn() }))

vi.mock('../contexts/AuthContext', () => ({ useAuth: () => auth }))

const activities = [
  {
    source: 'discussion_post', id: 1, action: 'Created post', target: '1',
    label: 'Transit funding', section: 'discuss', occurred_at: '2026-12-08T12:00:00Z', detail: 'A civic post',
  },
  {
    source: 'forecast_vote', id: 2, action: 'Voted on forecast', target: '22',
    label: 'Will the bill pass?', section: 'forecasts', occurred_at: '2026-12-08T11:00:00Z', detail: 'Voted Yes',
  },
  {
    source: 'saved_video', id: 3, action: 'Saved video', target: 'energy-markets',
    label: 'Energy markets explained', section: 'videos', occurred_at: '2026-12-07T10:00:00Z', detail: null,
  },
  {
    source: 'follow', id: 4, action: 'Followed entity', target: 'aaron_bean',
    label: 'Aaron Bean', section: 'follows', occurred_at: '2026-12-06T10:00:00Z', detail: null,
  },
]

describe('AccountActivity', () => {
  beforeEach(() => {
    auth.authedFetch.mockReset()
    auth.authedFetch.mockResolvedValue({
      ok: true,
      json: async () => ({ items: activities, has_more: false }),
    })
  })

  it('shows the private activity dashboard with every filter visible', async () => {
    render(<MemoryRouter><AccountActivity /></MemoryRouter>)

    await waitFor(() => expect(screen.getByText('Transit funding')).toBeTruthy())
    expect(screen.getByText(/Private to you/)).toBeTruthy()
    for (const label of ['All', 'Posts', 'Forecasts', 'Votes', 'Likes', 'Saves', 'Comments', 'Follows']) {
      expect(screen.getByRole('button', { name: label })).toBeTruthy()
    }
    expect(screen.getByText('Energy markets explained').closest('a')?.getAttribute('href')).toBe('/videos/energy-markets')
  })

  it('filters the loaded feed without horizontal menu navigation', async () => {
    render(<MemoryRouter><AccountActivity /></MemoryRouter>)
    await screen.findByText('Transit funding')

    fireEvent.click(screen.getByRole('button', { name: 'Votes' }))

    expect(screen.getByText('Will the bill pass?')).toBeTruthy()
    expect(screen.queryByText('Transit funding')).toBeNull()
    expect(screen.getByRole('button', { name: 'Votes' }).getAttribute('aria-pressed')).toBe('true')
  })
})
