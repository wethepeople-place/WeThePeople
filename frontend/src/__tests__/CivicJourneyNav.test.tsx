import { act, render, screen, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, expect, it, vi } from 'vitest';
import CivicJourneyNav from '../components/CivicJourneyNav';
import { PoliticsSectorHeader } from '../components/SectorHeader';

beforeEach(() => {
  Object.defineProperty(window, 'matchMedia', {
    configurable: true,
    value: vi.fn().mockReturnValue({ matches: false, addEventListener: vi.fn(), removeEventListener: vi.fn() }),
  });
});

it('keeps Feed in the mobile navigation and removes the duplicate desktop bottom navigation', () => {
  render(<MemoryRouter initialEntries={['/videos']}><CivicJourneyNav /></MemoryRouter>);
  const mobile = screen.getByRole('navigation', { name: 'Primary' });
  expect(mobile.className).toContain('lg:hidden');
  expect(within(mobile).getByRole('link', { name: 'Feed' }).getAttribute('href')).toBe('/videos');
  expect(within(mobile).getByRole('link', { name: 'Feed' }).getAttribute('aria-current')).toBe('page');
  expect(screen.queryByRole('navigation', { name: 'Civic journey' })).toBeNull();
  expect(document.body.style.paddingBottom).toBe('');
  expect(screen.queryByRole('link', { name: 'Videos' })).toBeNull();
});

it('keeps the approved seven-item dark mobile navigation', () => {
  render(<MemoryRouter initialEntries={['/videos']}><CivicJourneyNav /></MemoryRouter>);
  const mobile = screen.getByRole('navigation', { name: 'Primary' });
  for (const label of ['Feed', 'Agenda', 'Jobs', 'ACT', 'Reps', 'Laws', 'Forecasts']) expect(within(mobile).getByRole('link', { name: label })).toBeTruthy();
  expect(within(mobile).getByRole('link', { name: 'Jobs' }).getAttribute('href')).toBe('/jobs');
  expect(within(mobile).queryByText('More')).toBeNull();
  expect(screen.queryByRole('link', { name: 'Create a civic post' })).toBeNull();
  expect(screen.queryByRole('navigation', { name: 'Desktop primary navigation' })).toBeNull();
});

it('hides the mobile navigation when content scrolls up and restores it on reverse scroll', () => {
  let scrollY = 20;
  Object.defineProperty(window, 'scrollY', { configurable: true, get: () => scrollY });
  Object.defineProperty(window, 'matchMedia', {
    configurable: true,
    value: vi.fn().mockReturnValue({ matches: true, addEventListener: vi.fn(), removeEventListener: vi.fn() }),
  });
  vi.spyOn(window, 'requestAnimationFrame').mockImplementation((callback) => {
    callback(0);
    return 1;
  });

  render(<MemoryRouter initialEntries={['/videos']}><CivicJourneyNav /></MemoryRouter>);
  const mobile = screen.getByRole('navigation', { name: 'Primary' });
  expect(mobile.getAttribute('data-hidden')).toBe('false');

  for (const position of [24, 28, 34]) {
    scrollY = position;
    act(() => window.dispatchEvent(new Event('scroll')));
  }
  expect(mobile.getAttribute('data-hidden')).toBe('true');
  expect(mobile.className).toContain('translate-y-[120%]');

  for (const position of [30, 26, 20]) {
    scrollY = position;
    act(() => window.dispatchEvent(new Event('scroll')));
  }
  expect(mobile.getAttribute('data-hidden')).toBe('false');
  expect(mobile.className).toContain('translate-y-0');
});

it('removes the sector header gap only when the feed requests a flush layout', () => {
  const { rerender } = render(<MemoryRouter><PoliticsSectorHeader /></MemoryRouter>);
  let header = screen.getByRole('button', { name: 'politics' }).closest('nav');
  expect(header?.className).toContain('mb-8');
  expect(header?.className).not.toContain('mb-0');

  rerender(<MemoryRouter><PoliticsSectorHeader flushBottom /></MemoryRouter>);
  header = screen.getByRole('button', { name: 'politics' }).closest('nav');
  expect(header?.className).toContain('mb-0');
  expect(header?.className).not.toContain('mb-8');
});


