import { act, render, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import FacebookVideoPlayer from '../components/FacebookVideoPlayer';

describe('FacebookVideoPlayer', () => {
  afterEach(() => { delete window.FB; });

  it('mutes and starts the matching Meta player when it is ready', async () => {
    const player = { mute: vi.fn(), pause: vi.fn(), play: vi.fn() };
    let ready: ((message: { id?: string; instance?: typeof player; type?: string }) => void) | undefined;
    window.FB = {
      Event: {
        subscribe: vi.fn((_event, handler) => { ready = handler; }),
        unsubscribe: vi.fn(),
      },
      XFBML: { parse: vi.fn() },
    };

    const { container, unmount } = render(<FacebookVideoPlayer canonicalUrl="https://www.facebook.com/reel/1712199623829904" title="Facebook reel" onError={vi.fn()} />);
    await waitFor(() => expect(window.FB?.XFBML.parse).toHaveBeenCalled());
    const id = container.querySelector('.fb-video')?.id || '';
    act(() => ready?.({ id, instance: player, type: 'video' }));
    expect(player.mute).toHaveBeenCalledOnce();
    expect(player.play).toHaveBeenCalledOnce();

    unmount();
    expect(player.pause).toHaveBeenCalledOnce();
  });
});

