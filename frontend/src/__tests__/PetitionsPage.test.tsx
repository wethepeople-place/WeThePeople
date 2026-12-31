import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import PetitionsPage from '../pages/PetitionsPage';

const { fetchPetitionsMock } = vi.hoisted(() => ({ fetchPetitionsMock: vi.fn() }));

vi.mock('../api/civic', () => ({
  fetchPetitions: fetchPetitionsMock,
}));

describe('PetitionsPage topic search', () => {
  afterEach(cleanup);

  beforeEach(() => {
    fetchPetitionsMock.mockReset();
    fetchPetitionsMock.mockResolvedValue({ enabled: true, total: 0, items: [] });
  });

  it('shows the Act panel and lists petitions immediately without a search', async () => {
    fetchPetitionsMock.mockResolvedValueOnce({ enabled: true, total: 1, items: [
      { id: 7, title: 'Protect local parks', status: 'open', signature_count: 1, signature_goal: 100 },
    ] });
    render(<MemoryRouter initialEntries={['/act/petitions']}><PetitionsPage /></MemoryRouter>);
    expect(screen.getByRole('link', { name: 'Create petition' }).getAttribute('href')).toBe('/act/petitions/new');
    expect(screen.getByRole('button', { name: 'Search petitions' })).toBeTruthy();
    expect((await screen.findByRole('link', { name: 'View and sign petition' })).getAttribute('href')).toBe('/act/petitions/7');
    expect(screen.queryByText('View all petition results')).toBeNull();
    expect(fetchPetitionsMock).toHaveBeenCalledWith(undefined, expect.any(AbortSignal));
    expect(screen.queryByText('No match found')).toBeNull();
  });

  it('loads the feed topic immediately and shows it in the petition search', async () => {
    render(<MemoryRouter initialEntries={['/act/petitions?topic=hemp-cannabis&q=Hemp+%26+Cannabis']}><PetitionsPage /></MemoryRouter>);

    expect((screen.getByRole('textbox', { name: 'Search petitions' }) as HTMLInputElement).value).toBe('Hemp & Cannabis');
    expect(screen.getByRole('heading', { name: 'Community petitions', level: 1 })).toBeTruthy();
    await waitFor(() => expect(fetchPetitionsMock).toHaveBeenCalledWith({ issue_slug: 'hemp-cannabis' }, expect.any(AbortSignal)));
    expect((await screen.findByRole('link', { name: 'Start a Hemp & Cannabis petition' })).getAttribute('href'))
      .toBe('/act/petitions/new?topic=hemp-cannabis&q=Hemp+%26+Cannabis');
  });

  it('switches from the topic filter to a new keyword when the user searches', async () => {
    render(<MemoryRouter initialEntries={['/act/petitions?topic=hemp-cannabis&q=Hemp+%26+Cannabis']}><PetitionsPage /></MemoryRouter>);
    await waitFor(() => expect(fetchPetitionsMock).toHaveBeenCalledWith({ issue_slug: 'hemp-cannabis' }, expect.any(AbortSignal)));

    fireEvent.change(screen.getByRole('textbox', { name: 'Search petitions' }), { target: { value: 'housing' } });
    fireEvent.submit(screen.getByRole('search'));

    await waitFor(() => expect(fetchPetitionsMock).toHaveBeenLastCalledWith({ q: 'housing' }, expect.any(AbortSignal)));
  });
});

