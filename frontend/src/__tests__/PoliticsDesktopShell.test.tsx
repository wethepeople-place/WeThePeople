import { render, screen, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it } from 'vitest';

import PoliticsDesktopShell, { desktopSectorForPath, usesPoliticsDesktopSidebar } from '../components/PoliticsDesktopShell';

describe('PoliticsDesktopShell', () => {
  it.each([
    '/',
    '/sectors',
    '/issues/housing-rent',
    '/jobs',
    '/watch/community-7',
    '/politics',
    '/politics/legislation',
    '/act',
    '/agenda',
    '/forecasts',
    '/promises/candidate-1',
    '/messages',
    '/influence/closed-loops',
  ])('uses the shared sidebar on %s', (pathname) => {
    expect(usesPoliticsDesktopSidebar(pathname)).toBe(true);
  });

  it.each(['/finance', '/technology', '/search', '/account'])('does not use it on %s', (pathname) => {
    expect(usesPoliticsDesktopSidebar(pathname)).toBe(false);
  });

  it.each([
    ['/finance', 'finance'],
    ['/finance/contracts', 'finance'],
    ['/finance/affirm', 'finance'],
    ['/health/companies', 'health'],
    ['/technology/contracts', 'technology'],
    ['/energy', 'energy'],
    ['/transportation/compare', 'transportation'],
    ['/defense/company-1', 'defense'],
    ['/chemicals/lobbying', 'chemicals'],
    ['/agriculture/enforcement', 'agriculture'],
    ['/telecom', 'telecom'],
    ['/education/companies', 'education'],
  ])('selects the %s desktop sector', (pathname, expectedSector) => {
    expect(desktopSectorForPath(pathname)?.key).toBe(expectedSector);
  });

  it('renders the full Politics menu and reserves the desktop column', () => {
    render(
      <MemoryRouter initialEntries={['/politics/legislation']}>
        <PoliticsDesktopShell><main>Legislation</main></PoliticsDesktopShell>
      </MemoryRouter>,
    );

    expect(screen.getByTestId('sector-desktop-shell').className).toContain('xl:grid-cols-[184px_minmax(0,1fr)]');
    const sidebar = screen.getByRole('complementary', { name: 'Politics navigation' });
    expect(sidebar.className).toContain('z-20');
    expect(sidebar.className).toContain('bg-[var(--color-surface)]');
    expect(screen.getByRole('navigation', { name: 'Politics menu' })).toBeTruthy();
    expect(screen.getByRole('link', { name: 'Feed' }).getAttribute('href')).toBe('/');
    expect(screen.getAllByRole('button', { name: 'Open AI BRAIN' })).toHaveLength(1);
    expect(screen.getByRole('link', { name: 'Messages' }).getAttribute('href')).toBe('/messages');
    expect(screen.getByRole('link', { name: 'Legislation' }).getAttribute('aria-current')).toBe('page');
  });

  it('renders the Finance menu and treats institution profiles as Institutions', () => {
    render(
      <MemoryRouter initialEntries={['/finance/affirm']}>
        <PoliticsDesktopShell><main>Affirm</main></PoliticsDesktopShell>
      </MemoryRouter>,
    );

    expect(screen.getByTestId('sector-desktop-shell').getAttribute('data-sector')).toBe('finance');
    expect(screen.getByRole('complementary', { name: 'Finance navigation' })).toBeTruthy();
    expect(screen.getByRole('navigation', { name: 'Finance menu' })).toBeTruthy();
    expect(screen.getByRole('link', { name: 'Institutions' }).getAttribute('aria-current')).toBe('page');
  });

  it('keeps the compact Politics menu visible on Messages and marks it active', () => {
    render(
      <MemoryRouter initialEntries={['/messages']}>
        <PoliticsDesktopShell><main>Messages</main></PoliticsDesktopShell>
      </MemoryRouter>,
    );

    const sidebar = screen.getByRole('complementary', { name: 'Politics navigation' });
    expect(sidebar.className).toContain('py-2');
    expect(screen.getByRole('link', { name: 'Messages' }).getAttribute('aria-current')).toBe('page');
  });


  it('shows Petitions directly after ACT and links to the petition directory', () => {
    render(
      <MemoryRouter initialEntries={['/act/petitions']}>
        <PoliticsDesktopShell><main>Petitions</main></PoliticsDesktopShell>
      </MemoryRouter>,
    );

    const menu = screen.getByRole('navigation', { name: 'Politics menu' });
    const links = within(menu).getAllByRole('link');
    const actIndex = links.findIndex((link) => link.textContent === 'ACT');
    const petitionsIndex = links.findIndex((link) => link.textContent === 'Petitions');
    const petitions = within(menu).getByRole('link', { name: 'Petitions' });

    expect(petitionsIndex).toBe(actIndex + 1);
    expect(petitions.getAttribute('href')).toBe('/act/petitions');
    expect(petitions.getAttribute('aria-current')).toBe('page');
    expect(within(menu).getByRole('link', { name: 'ACT' }).getAttribute('aria-current')).toBeNull();
  });

  it('highlights a named Finance section instead of treating it as an institution profile', () => {
    render(
      <MemoryRouter initialEntries={['/finance/contracts']}>
        <PoliticsDesktopShell><main>Contracts</main></PoliticsDesktopShell>
      </MemoryRouter>,
    );

    expect(screen.getByRole('link', { name: 'Contracts' }).getAttribute('aria-current')).toBe('page');
    expect(screen.getByRole('link', { name: 'Institutions' }).getAttribute('aria-current')).toBeNull();
  });

  it('leaves pages outside the desktop sector routes untouched', () => {
    render(
      <MemoryRouter initialEntries={['/search']}>
        <PoliticsDesktopShell><main>Search</main></PoliticsDesktopShell>
      </MemoryRouter>,
    );

    expect(screen.queryByTestId('sector-desktop-shell')).toBeNull();
    expect(screen.queryByTestId('sector-desktop-sidebar')).toBeNull();
  });
});

