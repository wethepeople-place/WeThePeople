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

  it('loads the feed topic immediately and shows it in the petition search', async () => {
    render(<MemoryRouter initialEntries={['/act/petitions?topic=hemp-cannabis&q=Hemp+%26+Cannabis']}><PetitionsPage /></MemoryRouter>);

    expect((screen.getByRole('searchbox', { name: 'Search petitions' }) as HTMLInputElement).value).toBe('Hemp & Cannabis');
    expect(screen.getByRole('heading', { name: 'Petitions for Hemp & Cannabis' })).toBeTruthy();
    await waitFor(() => expect(fetchPetitionsMock).toHaveBeenCalledWith({ issue_slug: 'hemp-cannabis' }));
    expect((await screen.findByRole('link', { name: 'Start a Hemp & Cannabis petition' })).getAttribute('href'))
      .toBe('/act/petitions/new?topic=hemp-cannabis&q=Hemp+%26+Cannabis');
  });

  it('switches from the topic filter to a new keyword when the user searches', async () => {
    render(<MemoryRouter initialEntries={['/act/petitions?topic=hemp-cannabis&q=Hemp+%26+Cannabis']}><PetitionsPage /></MemoryRouter>);
    await waitFor(() => expect(fetchPetitionsMock).toHaveBeenCalledWith({ issue_slug: 'hemp-cannabis' }));

    fireEvent.change(screen.getByRole('searchbox', { name: 'Search petitions' }), { target: { value: 'housing' } });
    fireEvent.submit(screen.getByRole('search'));

    await waitFor(() => expect(fetchPetitionsMock).toHaveBeenLastCalledWith({ q: 'housing' }));
  });
});

