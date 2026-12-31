// @vitest-environment-options {"url":"https://politicsgram.com/"}
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter, Link } from 'react-router-dom'
import AnalyticsChoice from './AnalyticsChoice'

function mount() {
  render(<MemoryRouter initialEntries={['/?post=123']}>
    <AnalyticsChoice />
    <Link to="/politics/people/private-name?q=private-search">Next</Link>
  </MemoryRouter>)
}
beforeEach(() => vi.stubEnv('VITE_SITE_IDENTITY', 'politicsgram'))
afterEach(() => {
  cleanup()
  vi.unstubAllEnvs()
  localStorage.clear()
  document.getElementById('pg-ga')?.remove()
  Reflect.deleteProperty(window, 'dataLayer')
})
it('keeps the tag absent before a decision and after declining across visits', () => {
  mount()
  expect(document.getElementById('pg-ga')).toBeNull()
  fireEvent.click(screen.getByText('Decline'))
  cleanup()
  mount()
  expect(screen.queryByText('Decline')).toBeNull()
  expect(document.getElementById('pg-ga')).toBeNull()
})
it('loads once after consent and sends only broad sections on route changes', async () => {
  mount()
  fireEvent.click(screen.getByText('Allow analytics'))
  const events = () => (Reflect.get(window, 'dataLayer') ?? []) as IArguments[]
  const views = () => events().filter(e => e[1] === 'page_view').map(e => e[2].page_location)
  await waitFor(() => expect(views()).toEqual(['https://politicsgram.com/']))
  const start = events().findIndex(e => e[0] === 'js')
  const early = events().slice(0, start)
  expect(start).toBeGreaterThan(0)
  expect(early.find(e => e[0] === 'set')?.[1]).toMatchObject({
    send_page_view: false, page_title: 'Feed', page_location: 'https://politicsgram.com/',
  })
  expect(early.find(e => e[0] === 'config')?.[2].send_page_view).toBe(false)
  fireEvent.click(screen.getByText('Next'))
  await waitFor(() => expect(views()).toEqual(['https://politicsgram.com/', 'https://politicsgram.com/politics']))
  expect(document.querySelectorAll('#pg-ga')).toHaveLength(1)
  expect(JSON.stringify(events())).not.toMatch(/private-|post=/)
  localStorage.setItem('pg.analytics.v1','no')
  fireEvent(window, new StorageEvent('storage'))
  expect(Reflect.get(window,'ga-disable-G-K7NRHTG2FQ')).toBe(true)
})
it('leaves the other site alone', () => {
  vi.stubEnv('VITE_SITE_IDENTITY', 'wethepeople')
  mount()
  expect(screen.queryByText('Allow analytics')).toBeNull()
  expect(document.getElementById('pg-ga')).toBeNull()
})
