import { act, render } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import useMobileHeaderAutoHide from '../hooks/useMobileHeaderAutoHide';

function Harness() {
  useMobileHeaderAutoHide();
  return null;
}

describe('mobile header auto-hide', () => {
  beforeEach(() => {
    vi.stubGlobal('matchMedia', vi.fn(() => ({
      matches: true,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    })));
    vi.stubGlobal('requestAnimationFrame', (callback: FrameRequestCallback) => {
      callback(0);
      return 1;
    });
    Object.defineProperty(window, 'scrollY', { configurable: true, value: 0, writable: true });
  });

  afterEach(() => {
    document.documentElement.classList.remove('wtp-mobile-header-hidden');
    vi.unstubAllGlobals();
  });

  it('hides while scrolling down and returns while scrolling up', () => {
    render(<Harness />);

    act(() => {
      Object.defineProperty(window, 'scrollY', { configurable: true, value: 80, writable: true });
      window.dispatchEvent(new Event('scroll'));
    });
    expect(document.documentElement.classList.contains('wtp-mobile-header-hidden')).toBe(true);

    act(() => {
      Object.defineProperty(window, 'scrollY', { configurable: true, value: 40, writable: true });
      window.dispatchEvent(new Event('scroll'));
    });
    expect(document.documentElement.classList.contains('wtp-mobile-header-hidden')).toBe(false);
  });
});
