import { render, screen, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, expect, it, vi } from 'vitest';
import CivicJourneyNav from '../components/CivicJourneyNav';

beforeEach(() => {
  Object.defineProperty(window, 'matchMedia', {
    configurable: true,
    value: vi.fn().mockReturnValue({ matches: false, addEventListener: vi.fn(), removeEventListener: vi.fn() }),
  });
});

it('renames the existing videos destination to Feed without changing its route', () => {
  render(<MemoryRouter initialEntries={['/videos']}><CivicJourneyNav /></MemoryRouter>);
  const desktop = screen.getByRole('navigation', { name: 'Civic journey' });
  expect(desktop.className).toContain('fixed');
  expect(desktop.className).toContain('bottom-3');
  expect(desktop.className).not.toContain('sticky');
  expect(within(desktop).getByRole('link', { name: 'Feed' }).getAttribute('href')).toBe('/videos');
  expect(within(desktop).getByRole('link', { name: 'Feed' }).getAttribute('aria-current')).toBe('page');
  expect(screen.queryByRole('link', { name: 'Videos' })).toBeNull();
});

it('keeps the approved seven-item dark mobile navigation', () => {
  render(<MemoryRouter initialEntries={['/videos']}><CivicJourneyNav /></MemoryRouter>);
  const mobile = screen.getByRole('navigation', { name: 'Primary' });
  for (const label of ['Feed', 'Agenda', 'Jobs', 'ACT', 'Reps', 'Laws', 'Forecasts']) expect(within(mobile).getByRole('link', { name: label })).toBeTruthy();
  expect(within(mobile).getByRole('link', { name: 'Jobs' }).getAttribute('href')).toBe('/issues/jobs-unemployment#federal-jobs');
  expect(within(mobile).queryByText('More')).toBeNull();
  expect(screen.queryByRole('link', { name: 'Create a civic post' })).toBeNull();
  expect(screen.queryByRole('navigation', { name: 'Desktop primary navigation' })).toBeNull();
});


