import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { Link, MemoryRouter, Route, Routes } from 'react-router-dom';

import RouteScrollManager from '../components/RouteScrollManager';

function Journey() {
  return <>
    <RouteScrollManager />
    <Link to="/politics/find-rep?issue=immigration">Find representatives</Link>
    <Link to="/issues/immigration#legislation">Review legislation</Link>
    <Routes>
      <Route path="*" element={<p>Current page</p>} />
    </Routes>
  </>;
}

describe('RouteScrollManager', () => {
  afterEach(() => vi.restoreAllMocks());

  it('starts a normal client-side destination at the top', async () => {
    const scrollTo = vi.spyOn(window, 'scrollTo').mockImplementation(() => undefined);
    render(<MemoryRouter initialEntries={['/issues/immigration']}><Journey /></MemoryRouter>);
    await waitFor(() => expect(scrollTo).toHaveBeenCalled());
    scrollTo.mockClear();

    fireEvent.click(screen.getByRole('link', { name: 'Find representatives' }));

    await waitFor(() => expect(scrollTo).toHaveBeenCalledWith({ top: 0, left: 0, behavior: 'auto' }));
  });

  it('does not override intentional hash-anchor navigation', async () => {
    const scrollTo = vi.spyOn(window, 'scrollTo').mockImplementation(() => undefined);
    render(<MemoryRouter initialEntries={['/issues/immigration']}><Journey /></MemoryRouter>);
    await waitFor(() => expect(scrollTo).toHaveBeenCalled());
    scrollTo.mockClear();

    fireEvent.click(screen.getByRole('link', { name: 'Review legislation' }));

    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(scrollTo).not.toHaveBeenCalled();
  });
});
