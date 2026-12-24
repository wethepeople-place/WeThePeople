import { act, fireEvent, render, screen, within } from '@testing-library/react';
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

it('keeps Feed in the mobile navigation and removes the duplicate tablet and desktop bottom navigation', () => {
  render(<MemoryRouter initialEntries={['/']}><CivicJourneyNav /></MemoryRouter>);
  const mobile = screen.getByRole('navigation', { name: 'Primary' });
  expect(mobile.className).toContain('md:hidden');
  const feed = within(mobile).getByRole('link', { name: 'Feed' });
  expect(feed.getAttribute('href')).toBe('/');
  expect(within(mobile).getByRole('link', { name: 'Feed' }).getAttribute('aria-current')).toBe('page');
  expect(feed.className).toContain('border-[#0A84FF]');
  expect(feed.className).toContain('bg-[#0A84FF]/[.07]');
  expect(feed.className).not.toContain('bg-[#F5B800]');
  expect(feed.className).toContain('min-h-16');
  expect(feed.className).toContain('touch-manipulation');
  expect(screen.queryByRole('navigation', { name: 'Civic journey' })).toBeNull();
  expect(document.body.style.paddingBottom).toBe('');
  expect(screen.queryByRole('link', { name: 'Videos' })).toBeNull();
});

it('shows Feed, Agenda, Post, AI BRAIN, Messages, and Profile in the mobile navigation', () => {
  render(<MemoryRouter initialEntries={['/']}><CivicJourneyNav /></MemoryRouter>);
  const mobile = screen.getByRole('navigation', { name: 'Primary' });
  for (const label of ['Feed', 'Agenda', 'Post', 'Messages', 'Profile']) expect(within(mobile).getByRole('link', { name: label })).toBeTruthy();
  expect(within(mobile).getByRole('button', { name: 'Open AI BRAIN' })).toBeTruthy();
  for (const label of ['Jobs', 'ACT', 'Reps', 'Laws', 'Forecasts', 'More']) expect(within(mobile).queryByText(label)).toBeNull();
  expect(within(mobile).getByRole('link', { name: 'Post' }).getAttribute('href')).toBe('/?compose=1');
  expect(within(mobile).getByRole('link', { name: 'Post' }).className).toContain('border-[#F5B800]');
  expect(within(mobile).getByRole('link', { name: 'Post' }).className).not.toContain('bg-[#F5B800]/[.08]');
  expect(within(mobile).getByRole('link', { name: 'Messages' }).getAttribute('href')).toBe('/messages');
  expect(within(mobile).getByRole('link', { name: 'Profile' }).getAttribute('href')).toBe('/account');
  expect(mobile.querySelector('.grid')?.className).toContain('grid-cols-6');
  expect(screen.queryByRole('navigation', { name: 'Desktop primary navigation' })).toBeNull();
});

it('selects Post instead of Feed when the composer query is active', () => {
  render(<MemoryRouter initialEntries={['/?compose=1']}><CivicJourneyNav /></MemoryRouter>);
  const mobile = screen.getByRole('navigation', { name: 'Primary' });
  expect(within(mobile).getByRole('link', { name: 'Post' }).className).toContain('bg-[#F5B800]/[.08]');
  expect(within(mobile).getByRole('link', { name: 'Feed' }).className).not.toContain('border-[#0A84FF]');
});

it('gives Agenda the same blue outlined active target as Feed', () => {
  render(<MemoryRouter initialEntries={['/agenda']}><CivicJourneyNav /></MemoryRouter>);
  const mobile = screen.getByRole('navigation', { name: 'Primary' });
  const agenda = within(mobile).getByRole('link', { name: 'Agenda' });
  expect(agenda.getAttribute('aria-current')).toBe('page');
  expect(agenda.className).toContain('border-[#0A84FF]');
  expect(agenda.className).toContain('bg-[#0A84FF]/[.07]');
  expect(agenda.className).not.toContain('bg-[#F5B800]');
  expect(agenda.className).toContain('min-h-16');
  expect(agenda.className).toContain('touch-manipulation');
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

  render(<MemoryRouter initialEntries={['/']}><CivicJourneyNav /></MemoryRouter>);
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



it('includes the petition directory in the compact main menu', () => {
  render(<MemoryRouter initialEntries={['/act/petitions']}><PoliticsSectorHeader /></MemoryRouter>);

  fireEvent.click(screen.getByRole('button', { name: 'Open main navigation' }));
  const menu = screen.getByRole('menu', { name: /main navigation/i });
  expect(within(menu).getByRole('menuitem', { name: 'Feed' }).getAttribute('href')).toBe('/');
  const petitions = within(menu).getByRole('menuitem', { name: 'Petitions' });

  expect(petitions.getAttribute('href')).toBe('/act/petitions');
  expect(petitions.getAttribute('aria-current')).toBe('page');
});
