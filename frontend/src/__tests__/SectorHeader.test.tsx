import { fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it } from 'vitest';

import { FinanceSectorHeader, PoliticsSectorHeader } from '../components/SectorHeader';

describe('SectorHeader mobile containment', () => {
  it('marks Feed active on the root feed route', () => {
    render(
      <MemoryRouter initialEntries={['/']}>
        <PoliticsSectorHeader />
      </MemoryRouter>,
    );

    expect(screen.getByRole('button', { name: 'Open politics navigation' }).textContent).toContain('Feed');

    fireEvent.click(screen.getByRole('button', { name: 'Open politics navigation' }));
    expect(screen.getByRole('menuitem', { name: 'Feed' }).getAttribute('aria-current')).toBe('page');
    expect(screen.getByRole('menuitem', { name: 'Sectors' }).getAttribute('aria-current')).toBeNull();
  });

  it('uses a compact dropdown instead of a horizontal scroller on mobile', () => {
    render(
      <MemoryRouter initialEntries={['/politics/legislation']}>
        <PoliticsSectorHeader />
      </MemoryRouter>,
    );
    const trigger = screen.getByRole('button', { name: 'Open politics navigation' });
    const desktopNav = screen.getByTestId('sector-desktop-nav');

    expect(trigger.textContent).toContain('Legislation');
    expect(trigger.className).not.toContain('overflow-x-auto');
    expect(desktopNav.className).toContain('hidden');
    expect(desktopNav.className).toContain('sm:flex');
    expect(desktopNav.className).not.toContain('overflow-x-auto');

    fireEvent.click(trigger);
    expect(screen.getByRole('menu', { name: 'politics navigation' })).toBeTruthy();
    expect(screen.getByRole('menuitem', { name: 'Legislation' }).getAttribute('aria-current')).toBe('page');
  });

  it('links the Sectors tab to the sector directory', () => {
    const { getAllByRole } = render(<MemoryRouter><PoliticsSectorHeader /></MemoryRouter>);
    const sectorLinks = getAllByRole('link', { name: 'Sectors' });

    expect(sectorLinks.length).toBeGreaterThan(0);
    sectorLinks.forEach((link) => {
      expect(link.getAttribute('href')).toBe('/sectors');
    });
  });

  it('links the politics menu to the general promises directory', () => {
    const { getByRole } = render(<MemoryRouter><PoliticsSectorHeader /></MemoryRouter>);

    expect(getByRole('link', { name: 'Promises' }).getAttribute('href')).toBe('/promises');
  });
  it('hides the horizontal politics header when the shared desktop sidebar is available', () => {
    const { container } = render(
      <MemoryRouter initialEntries={['/politics']}>
        <PoliticsSectorHeader />
      </MemoryRouter>,
    );

    expect(container.querySelector('.wtp-sector-header')?.className).toContain('xl:hidden');
  });

  it('hides the horizontal Finance header when the shared desktop sidebar is available', () => {
    const { container } = render(
      <MemoryRouter initialEntries={['/finance/contracts']}>
        <FinanceSectorHeader />
      </MemoryRouter>,
    );

    expect(container.querySelector('.wtp-sector-header')?.className).toContain('xl:hidden');
  });
});
