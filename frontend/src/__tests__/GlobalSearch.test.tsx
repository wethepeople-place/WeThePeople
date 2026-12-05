import { act, fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, expect, it, vi } from 'vitest';

import GlobalSearch from '../components/GlobalSearch';
import { openGlobalSearch } from '../components/searchBus';
import { fastSearch } from '../api/search';

vi.mock('../api/search', () => ({ fastSearch: vi.fn() }));

afterEach(() => {
  vi.useRealTimers();
  vi.clearAllMocks();
});

it('opens from the shared search trigger and shows cross-site results', async () => {
  vi.useFakeTimers();
  vi.mocked(fastSearch).mockResolvedValue({
    query: 'health',
    results: [{
      entity_type: 'promise',
      entity_id: '7',
      title: 'Lower health care costs',
      snippet: 'A promise to reduce prescription drug prices.',
      sector: 'healthcare',
      url: '/promises/person/7',
    }],
  });

  render(<MemoryRouter><GlobalSearch /></MemoryRouter>);
  act(() => openGlobalSearch());
  expect(screen.getByRole('dialog', { name: 'Search WeThePeople' })).toBeTruthy();

  fireEvent.change(screen.getByRole('searchbox', { name: 'Search the site' }), { target: { value: 'health' } });
  await act(async () => {
    vi.advanceTimersByTime(250);
    await Promise.resolve();
  });
  expect(screen.getByText('Lower health care costs')).toBeTruthy();
  expect(fastSearch).toHaveBeenCalledWith('health', expect.objectContaining({ limit: 30 }));
});

it('reserves Ctrl+K for site search', () => {
  render(<MemoryRouter><GlobalSearch /></MemoryRouter>);
  fireEvent.keyDown(window, { key: 'k', ctrlKey: true });
  expect(screen.getByRole('dialog', { name: 'Search WeThePeople' })).toBeTruthy();
});
