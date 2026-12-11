import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it } from 'vitest';

import PoliticsDesktopShell, { usesPoliticsDesktopSidebar } from '../components/PoliticsDesktopShell';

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
    '/influence/closed-loops',
  ])('uses the shared sidebar on %s', (pathname) => {
    expect(usesPoliticsDesktopSidebar(pathname)).toBe(true);
  });

  it.each(['/finance', '/technology', '/search', '/account'])('does not use it on %s', (pathname) => {
    expect(usesPoliticsDesktopSidebar(pathname)).toBe(false);
  });

  it('renders the full Politics menu and reserves the desktop column', () => {
    render(
      <MemoryRouter initialEntries={['/politics/legislation']}>
        <PoliticsDesktopShell><main>Legislation</main></PoliticsDesktopShell>
      </MemoryRouter>,
    );

    expect(screen.getByTestId('politics-desktop-shell').className).toContain('xl:grid-cols-[220px_minmax(0,1fr)]');
    const sidebar = screen.getByRole('complementary', { name: 'Politics navigation' });
    expect(sidebar.className).toContain('z-20');
    expect(sidebar.className).toContain('bg-[#0D131F]');
    expect(screen.getByRole('navigation', { name: 'Politics menu' })).toBeTruthy();
    expect(screen.getByRole('link', { name: 'Feed' }).getAttribute('href')).toBe('/');
    expect(screen.getByRole('link', { name: 'Legislation' }).getAttribute('aria-current')).toBe('page');
  });

  it('leaves non-Politics pages untouched', () => {
    render(
      <MemoryRouter initialEntries={['/finance']}>
        <PoliticsDesktopShell><main>Finance</main></PoliticsDesktopShell>
      </MemoryRouter>,
    );

    expect(screen.queryByTestId('politics-desktop-shell')).toBeNull();
    expect(screen.queryByRole('complementary', { name: 'Politics navigation' })).toBeNull();
  });
});

