import { fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';

import EcosystemNav from '../components/EcosystemNav';
import { ThemeProvider } from '../contexts/ThemeContext';

const authState = vi.hoisted(() => ({ isAuthenticated: false }));
const getMessageSummaryMock = vi.hoisted(() => vi.fn());

vi.mock('../contexts/AuthContext', () => ({
  useAuth: () => ({ isAuthenticated: authState.isAuthenticated, authedFetch: vi.fn() }),
}));
vi.mock('../api/messages', () => ({
  getMessageSummary: (...args: unknown[]) => getMessageSummaryMock(...args),
}));
vi.mock('../components/UserMenu', () => ({
  default: ({ messageCount, compact = false }: { messageCount?: number; compact?: boolean }) => <div data-testid="user-menu" data-message-count={messageCount} data-compact={compact ? 'true' : 'false'} />,
}));

beforeEach(() => {
  authState.isAuthenticated = false;
  getMessageSummaryMock.mockReset();
  window.localStorage.clear();
});

afterEach(() => vi.unstubAllEnvs());

it('uses the PoliticsGram wordmark and a same-site home link for that build', () => {
  vi.stubEnv('VITE_SITE_IDENTITY', 'politicsgram');
  render(<MemoryRouter initialEntries={['/agenda']}><EcosystemNav active="core" /></MemoryRouter>);

  const home = screen.getByRole('link', { name: 'PoliticsGram home' });
  expect(home.getAttribute('href')).toBe('/');
  expect(home.textContent).toContain('PG');
  expect(screen.getByRole('button', { name: 'Search PoliticsGram' })).toBeTruthy();
});

it('shows the global quiz, search, AI BRAIN, and desktop post actions', () => {
  render(<MemoryRouter><EcosystemNav active="core" /></MemoryRouter>);

  expect(screen.queryByRole('link', { name: 'Civic Hub' })).toBeNull();
  const quizLink = screen.getByRole('link', { name: 'Choose priorities' });
  expect(quizLink.getAttribute('href')).toBe('/agenda?quiz=1');
  expect(quizLink.className).toContain('bg-white/[.04]');
  expect(quizLink.className).not.toContain('bg-[#F5B800]');
  expect(screen.getByRole('button', { name: 'Search WeThePeople' })).toBeTruthy();
  expect(screen.getByRole('button', { name: 'Open AI BRAIN' })).toBeTruthy();
  const postLink = screen.getByRole('link', { name: 'Create a civic post' });
  expect(postLink.getAttribute('href')).toBe('/videos?compose=1');
  expect(postLink.className).toContain('lg:inline-flex');
  expect(postLink.className).toContain('bg-[#F5B800]');
  expect(postLink.className).toContain('text-[#07090C]');
  expect(postLink.textContent).toContain('Post');
  expect(screen.getAllByText('WeThePeople')).toHaveLength(1);
  expect(screen.getByRole('link', { name: 'Log in' }).getAttribute('href')).toBe('/login');
  expect(screen.getByRole('link', { name: 'Sign up' }).getAttribute('href')).toBe('/signup');
});

it('switches themes and remembers the visitor preference', () => {
  render(
    <MemoryRouter>
      <ThemeProvider>
        <EcosystemNav active="core" />
      </ThemeProvider>
    </MemoryRouter>,
  );

  const toggle = screen.getByRole('button', { name: 'Dark mode active. Switch to light mode' });
  expect(document.documentElement.dataset.theme).toBe('dark');
  expect(toggle.textContent).toContain('Dark');

  fireEvent.click(toggle);

  expect(document.documentElement.dataset.theme).toBe('light');
  expect(window.localStorage.getItem('wtp-theme')).toBe('light');
  const lightToggle = screen.getByRole('button', { name: 'Light mode active. Switch to dark mode' });
  expect(lightToggle.textContent).toContain('Light');
});



it('places desktop Messages between Search and the profile menu with the shared unread count', async () => {
  authState.isAuthenticated = true;
  getMessageSummaryMock.mockResolvedValue({ unread_count: 2, request_count: 1, total_count: 3 });

  render(<MemoryRouter><EcosystemNav active="core" /></MemoryRouter>);

  const search = screen.getByRole('button', { name: 'Search WeThePeople' });
  const aiBrain = screen.getByRole('button', { name: 'Open AI BRAIN' });
  const messages = await screen.findByRole('link', { name: 'Messages, 3 unread' });
  const userMenus = screen.getAllByTestId('user-menu');
  const mobileMenu = userMenus.find((menu) => menu.getAttribute('data-compact') === 'true');
  const desktopMenu = userMenus.find((menu) => menu.getAttribute('data-compact') === 'false');
  const profileShell = desktopMenu?.parentElement;
  const actions = search.parentElement;
  const children = Array.from(actions?.children || []);

  expect(messages.getAttribute('href')).toBe('/messages');
  expect(messages.className).toContain('md:inline-flex');
  expect(userMenus).toHaveLength(2);
  expect(mobileMenu?.getAttribute('data-message-count')).toBe('3');
  expect(mobileMenu?.parentElement?.className).toContain('md:hidden');
  expect(desktopMenu?.getAttribute('data-message-count')).toBe('3');
  expect(children.indexOf(search)).toBeLessThan(children.indexOf(aiBrain));
  expect(children.indexOf(aiBrain)).toBeLessThan(children.indexOf(messages));
  expect(profileShell).toBeTruthy();
  expect(children.indexOf(messages)).toBeLessThan(children.indexOf(profileShell as Element));
});
