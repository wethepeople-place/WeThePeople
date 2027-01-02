import { afterEach, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import CivicGuide from '../components/ChatAgent';
import { askGuide } from '../api/guide';

vi.mock('../api/guide', () => ({
  getGuideRemaining: async () => ({ remaining: 5 }),
  askGuide: vi.fn(async () => ({ answer: 'Bill overview' })),
}));

afterEach(cleanup);
afterEach(() => vi.unstubAllEnvs());

it('sends the current record path without query parameters or fragments', async () => {
  render(<MemoryRouter initialEntries={['/politics/bill/H.R.1234?token=private#details']}><CivicGuide /></MemoryRouter>);
  fireEvent.click(screen.getByRole('button', { name: 'Open AI BRAIN' }));
  fireEvent.click(await screen.findByText('Explain this'));
  expect(await screen.findByText('Bill overview')).toBeTruthy();
  expect(askGuide).toHaveBeenCalledWith(
    'Explain what I am looking at on this page in simple terms.',
    { page: '/politics/bill/H.R.1234' },
    [],
  );
});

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
