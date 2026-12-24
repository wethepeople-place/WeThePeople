import { fireEvent, render, screen, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it } from 'vitest';

import { FinanceSectorHeader, PoliticsSectorHeader } from '../components/SectorHeader';
import { ThemeProvider } from '../contexts/ThemeContext';

describe('SectorHeader mobile containment', () => {
  it('exposes the persistent theme control in the mobile header', () => {
    window.localStorage.clear();
    render(
      <MemoryRouter initialEntries={['/politics']}>
        <ThemeProvider><PoliticsSectorHeader /></ThemeProvider>
      </MemoryRouter>,
    );

    const toggle = screen.getByRole('button', { name: 'Dark mode active. Switch to light mode' });
    fireEvent.click(toggle);

    expect(document.documentElement.dataset.theme).toBe('light');
    expect(window.localStorage.getItem('wtp-theme')).toBe('light');
    expect(screen.getByRole('button', { name: 'Light mode active. Switch to dark mode' })).toBeTruthy();
  });

  it('marks Feed active on the root feed route', () => {
    render(
      <MemoryRouter initialEntries={['/']}>
        <PoliticsSectorHeader />
      </MemoryRouter>,
    );

    expect(screen.getByRole('button', { name: 'Open main navigation' }).textContent).toContain('Menu');
    expect(screen.getByRole('button', { name: 'Choose sector' }).textContent).toContain('politics');

    fireEvent.click(screen.getByRole('button', { name: 'Open main navigation' }));
    expect(screen.getByRole('menuitem', { name: 'Feed' }).getAttribute('aria-current')).toBe('page');
    expect(screen.getByRole('menuitem', { name: 'Sectors' }).getAttribute('aria-current')).toBeNull();
  });

  it('uses a compact dropdown instead of a horizontal scroller on mobile', () => {
    render(
      <MemoryRouter initialEntries={['/politics/legislation']}>
        <PoliticsSectorHeader />
      </MemoryRouter>,
    );
    const trigger = screen.getByRole('button', { name: 'Open main navigation' });
    const desktopNav = screen.getByTestId('sector-desktop-nav');

    expect(trigger.textContent).toContain('Menu');
    expect(trigger.className).not.toContain('overflow-x-auto');
    expect(desktopNav.className).toContain('hidden');
    expect(desktopNav.className).toContain('sm:flex');
    expect(desktopNav.className).toContain('overflow-x-auto');
    expect(desktopNav.className).toContain('overscroll-x-contain');

    fireEvent.click(trigger);
    const menu = screen.getByRole('menu', { name: 'Main navigation' });
    expect(menu.className).toContain('left-0');
    expect(menu.parentElement?.querySelector('a[aria-label="WeThePeople home"]')).toBeTruthy();
    expect(screen.getByRole('menuitem', { name: 'Legislation' }).getAttribute('aria-current')).toBe('page');
  });

  it('collapses the menu label to an icon on narrow phones', () => {
    render(
      <MemoryRouter initialEntries={['/finance/institutions']}>
        <FinanceSectorHeader />
      </MemoryRouter>,
    );

    const trigger = screen.getByRole('button', { name: 'Open main navigation' });
    expect(trigger.className).toContain('max-[380px]:w-9');
    expect(trigger.querySelector('span')?.className).toContain('max-[380px]:hidden');
    expect(trigger.querySelector('svg')).toBeTruthy();
  });

  it('opens the sector switcher from the right-side mobile trigger', () => {
    render(
      <MemoryRouter initialEntries={['/politics']}>
        <PoliticsSectorHeader />
      </MemoryRouter>,
    );

    const trigger = screen.getByRole('button', { name: 'Choose sector' });
    expect(trigger.textContent).toContain('politics');

    fireEvent.click(trigger);
    const menu = screen.getByRole('menu', { name: 'Choose sector' });
    expect(menu).toBeTruthy();
    expect(within(menu).getByRole('menuitem', { name: /Politics/ }).getAttribute('aria-current')).toBe('page');
    expect(within(menu).getByRole('menuitem', { name: 'Finance' }).getAttribute('href')).toBe('/finance');
  });

  it('does not open either menu when the home logo is hovered', () => {
    render(
      <MemoryRouter initialEntries={['/politics']}>
        <PoliticsSectorHeader />
      </MemoryRouter>,
    );

    fireEvent.mouseEnter(screen.getByRole('link', { name: 'WeThePeople home' }));

    expect(screen.queryByRole('menu', { name: 'Switch sector' })).toBeNull();
    expect(screen.queryByRole('menu', { name: 'Choose sector' })).toBeNull();
    expect(screen.queryByRole('menu', { name: 'Main navigation' })).toBeNull();

    fireEvent.mouseEnter(screen.getByRole('button', { name: 'Switch sector' }));
    expect(screen.getByRole('menu', { name: 'Switch sector' })).toBeTruthy();
  });

  it('keeps main-menu links mounted through mousedown so taps can navigate', () => {
    render(
      <MemoryRouter initialEntries={['/politics']}>
        <PoliticsSectorHeader />
      </MemoryRouter>,
    );

    fireEvent.click(screen.getByRole('button', { name: 'Open main navigation' }));
    const agenda = screen.getByRole('menuitem', { name: 'Agenda' });
    fireEvent.mouseDown(agenda);
    expect(screen.getByRole('menuitem', { name: 'Agenda' })).toBeTruthy();
    fireEvent.click(agenda);
    expect(screen.queryByRole('menu', { name: 'Main navigation' })).toBeNull();
  });

  it('keeps sector links mounted through mousedown so taps can navigate', () => {
    render(
      <MemoryRouter initialEntries={['/politics']}>
        <PoliticsSectorHeader />
      </MemoryRouter>,
    );

    fireEvent.click(screen.getByRole('button', { name: 'Choose sector' }));
    const finance = within(screen.getByRole('menu', { name: 'Choose sector' })).getByRole('menuitem', { name: 'Finance' });
    fireEvent.mouseDown(finance);
    expect(within(screen.getByRole('menu', { name: 'Choose sector' })).getByRole('menuitem', { name: 'Finance' })).toBeTruthy();
    fireEvent.click(finance);
    expect(screen.queryByRole('menu', { name: 'Choose sector' })).toBeNull();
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

  it('lets the mobile feed header scroll out of view while preserving desktop navigation', () => {
    const { container } = render(<MemoryRouter><PoliticsSectorHeader flushBottom feedSidebarMode /></MemoryRouter>);
    const header = container.querySelector('.wtp-sector-header');
    expect(header?.className).toContain('wtp-feed-header');
    expect(header?.className).toContain('max-sm:relative');
    expect(header?.className).toContain('sticky');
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

