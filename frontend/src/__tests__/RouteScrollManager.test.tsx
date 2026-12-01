import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { Link, MemoryRouter, Route, Routes, useNavigate } from 'react-router-dom';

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

function FeedNavigationHarness() {
  const navigate = useNavigate();
  return <>
    <RouteScrollManager />
    <button type="button" onClick={() => navigate('/videos?post=7', { replace: true })}>Show feed post</button>
    <button type="button" onClick={() => navigate('/videos/community-42', { replace: true })}>Show feed video</button>
    <button type="button" onClick={() => navigate('/agenda')}>Open agenda</button>
  </>;
}

describe('RouteScrollManager Feed ownership', () => {
  afterEach(() => vi.restoreAllMocks());

  it('lets the Feed own scroll position while preserving normal route resets', async () => {
    const scrollTo = vi.spyOn(window, 'scrollTo').mockImplementation(() => undefined);
    render(<MemoryRouter initialEntries={['/videos?post=679']}><FeedNavigationHarness /></MemoryRouter>);

    expect(scrollTo).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: 'Show feed post' }));
    fireEvent.click(screen.getByRole('button', { name: 'Show feed video' }));
    expect(scrollTo).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole('button', { name: 'Open agenda' }));
    await waitFor(() => expect(scrollTo).toHaveBeenCalledWith({ top: 0, left: 0, behavior: 'auto' }));
  });
});
