import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import NativeCreatorVideo from '../components/NativeCreatorVideo';

const video = {
  upload_id: 'upload-123',
  playback_api_url: '/creator/videos/published/upload-123/playback',
  duration_seconds: 39,
};

describe('NativeCreatorVideo', () => {
  beforeEach(() => {
    Object.defineProperty(document, 'hidden', { configurable: true, value: false });
  });

  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('autoplays the active uploaded video muted and reuses its signed playback capability', async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({
        iframe_url: 'https://customer-example.cloudflarestream.com/signed-token/iframe',
        expires_at: '2099-01-01T00:00:00Z',
      }),
    });
    vi.stubGlobal('fetch', fetchMock);

    const { rerender } = render(
      <NativeCreatorVideo video={video} title="Creator upload" active />,
    );

    const player = await screen.findByTitle('Creator upload');
    expect(player.getAttribute('src')).toContain('autoplay=true');
    expect(player.getAttribute('src')).toContain('muted=true');
    expect(player.getAttribute('src')).toContain('preload=auto');
    expect(fetchMock).toHaveBeenCalledTimes(1);

    rerender(<NativeCreatorVideo video={video} title="Creator upload" active={false} />);
    expect(screen.queryByTitle('Creator upload')).toBeNull();
    expect(screen.getByRole('button', { name: 'Play creator video' })).toBeTruthy();

    rerender(<NativeCreatorVideo video={video} title="Creator upload" active />);
    expect(await screen.findByTitle('Creator upload')).toBeTruthy();
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it('respects reduced-motion until the viewer explicitly presses Play', async () => {
    const onActive = vi.fn();
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({
        iframe_url: 'https://customer-example.cloudflarestream.com/signed-token/iframe',
        expires_at: '2099-01-01T00:00:00Z',
      }),
    });
    vi.stubGlobal('fetch', fetchMock);

    render(
      <NativeCreatorVideo
        video={video}
        title="Creator upload"
        active
        reducedMotion
        onActive={onActive}
      />,
    );

    expect(screen.queryByTitle('Creator upload')).toBeNull();
    expect(fetchMock).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole('button', { name: 'Play creator video' }));
    expect(await screen.findByTitle('Creator upload')).toBeTruthy();
    expect(onActive).toHaveBeenCalledTimes(1);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it('does not fetch under data saver until the viewer explicitly presses Play', async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({
        iframe_url: 'https://customer-example.cloudflarestream.com/signed-token/iframe',
        expires_at: '2099-01-01T00:00:00Z',
      }),
    });
    vi.stubGlobal('fetch', fetchMock);

    render(
      <NativeCreatorVideo
        video={video}
        title="Creator upload"
        active
        reducedData
      />,
    );

    expect(screen.queryByTitle('Creator upload')).toBeNull();
    expect(screen.getByText('Data saver is on - press Play to load video')).toBeTruthy();
    expect(fetchMock).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole('button', { name: 'Play creator video' }));
    expect(await screen.findByTitle('Creator upload')).toBeTruthy();
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it('unloads playback while the browser tab is hidden', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({
        iframe_url: 'https://customer-example.cloudflarestream.com/signed-token/iframe',
        expires_at: '2099-01-01T00:00:00Z',
      }),
    }));

    render(<NativeCreatorVideo video={video} title="Creator upload" active />);
    expect(await screen.findByTitle('Creator upload')).toBeTruthy();

    Object.defineProperty(document, 'hidden', { configurable: true, value: true });
    document.dispatchEvent(new Event('visibilitychange'));

    await waitFor(() => expect(screen.queryByTitle('Creator upload')).toBeNull());
    expect(screen.getByRole('button', { name: 'Play creator video' })).toBeTruthy();
  });
});
