import { afterEach, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import CivicGuide from '../components/ChatAgent';

vi.mock('../api/guide', () => ({ getGuideRemaining: async () => ({ remaining: 5 }) }));

afterEach(cleanup);
afterEach(() => vi.unstubAllEnvs());

it('shows the PG badge in the PoliticsGram floating panel', async () => {
  vi.stubEnv('VITE_SITE_IDENTITY', 'politicsgram');
  render(<MemoryRouter><CivicGuide /></MemoryRouter>);
  fireEvent.click(screen.getByRole('button', { name: 'Open AI BRAIN' }));
  expect(await screen.findByText('PG')).toBeTruthy();
});

it.each([
  '/', '/watch/community-42', '/influence/network', '/influence/network/person/abraham_j_hamadeh',
  '/influence/network/tech/alphabet', '/search', '/about', '/messages', '/login',
])('opens AI Brain from the floating button on %s', async (path) => {
  render(<MemoryRouter initialEntries={[path]}><CivicGuide /></MemoryRouter>);
  const launcher = { name: 'Open AI BRAIN' };
  fireEvent.click(screen.getByRole('button', launcher));
  expect(screen.queryByRole('button', launcher)).toBeNull();
  fireEvent.click(await screen.findByRole('button', { name: 'Close chat' }));
  expect(screen.getByRole('button', launcher)).toBeTruthy();
});
