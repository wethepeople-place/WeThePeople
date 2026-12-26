import { act, render } from '@testing-library/react';
import { useRef } from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import useStableFeedScroll from '../hooks/useStableFeedScroll';

let resizeCallback: ResizeObserverCallback;

class ResizeObserverMock {
  constructor(callback: ResizeObserverCallback) { resizeCallback = callback; }
  observe() {}
  unobserve() {}
  disconnect() {}
}

function Feed() {
  const ref = useRef<HTMLDivElement>(null);
  useStableFeedScroll(ref);
  return <div ref={ref}><article data-video-id="one"><div data-feed-scroll-anchor>Video</div></article></div>;
}

describe('useStableFeedScroll', () => {
  beforeEach(() => {
    vi.stubGlobal('ResizeObserver', ResizeObserverMock);
    vi.spyOn(window, 'requestAnimationFrame').mockImplementation((callback) => { callback(0); return 1; });
    vi.spyOn(window, 'scrollBy').mockImplementation(() => undefined);
    Object.defineProperty(window, 'scrollY', { configurable: true, value: 300 });
  });

  afterEach(() => { vi.restoreAllMocks(); vi.unstubAllGlobals(); });

  it('compensates when the visible anchor is pushed down by content above it', () => {
    let anchorTop = 120;
    vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockImplementation(function (this: HTMLElement) {
      const isAnchor = this.hasAttribute('data-feed-scroll-anchor');
      const top = isAnchor ? anchorTop : 0;
      return { x: 0, y: top, top, left: 0, right: 600, bottom: top + 200, width: 600, height: 200, toJSON: () => ({}) };
    });
    render(<Feed />);

    anchorTop = 184;
    act(() => resizeCallback([], {} as ResizeObserver));

    expect(window.scrollBy).toHaveBeenCalledWith({ top: 64, behavior: 'instant' });
  });

  it.each([0, 64])('preserves user scroll when layout changes by %i px before the next frame', (layoutShift) => {
    let documentTop = 420;
    vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockImplementation(() => {
      const top = documentTop - window.scrollY;
      return { x: 0, y: top, top, left: 0, right: 600, bottom: top + 200, width: 600, height: 200, toJSON: () => ({}) };
    });
    vi.spyOn(window, 'requestAnimationFrame').mockReturnValue(1);
    render(<Feed />);

    Object.defineProperty(window, 'scrollY', { configurable: true, value: 420 });
    documentTop += layoutShift;
    act(() => {
      window.dispatchEvent(new Event('scroll'));
      resizeCallback([], {} as ResizeObserver);
      resizeCallback([], {} as ResizeObserver);
    });

    if (layoutShift) {
      expect(window.scrollBy).toHaveBeenCalledExactlyOnceWith({ top: layoutShift, behavior: 'instant' });
    } else {
      expect(window.scrollBy).not.toHaveBeenCalled();
    }
  });

  it('does not move the page when reserved geometry stays stable', () => {
    vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockReturnValue({ x: 0, y: 120, top: 120, left: 0, right: 600, bottom: 320, width: 600, height: 200, toJSON: () => ({}) });
    render(<Feed />);

    act(() => resizeCallback([], {} as ResizeObserver));

    expect(window.scrollBy).not.toHaveBeenCalled();
  });
});

