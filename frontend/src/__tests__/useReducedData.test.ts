import { act, renderHook } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import useReducedData, { prefersReducedData } from '../hooks/useReducedData';

describe('prefersReducedData', () => {
  it('honors the browser save-data preference', () => {
    expect(prefersReducedData({ saveData: true, effectiveType: '4g' })).toBe(true);
  });

  it('protects very slow connections even without an explicit preference', () => {
    expect(prefersReducedData({ saveData: false, effectiveType: 'slow-2g' })).toBe(true);
    expect(prefersReducedData({ saveData: false, effectiveType: '2g' })).toBe(true);
  });

  it('allows automatic loading on ordinary connections', () => {
    expect(prefersReducedData({ saveData: false, effectiveType: '3g' })).toBe(false);
    expect(prefersReducedData(undefined)).toBe(false);
  });

  it('honors the reduced-data media query when available', () => {
    expect(prefersReducedData(undefined, true)).toBe(true);
  });
});

describe('useReducedData', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('updates when the connection enters or leaves data saver', () => {
    const connection = Object.assign(new EventTarget(), { saveData: false, effectiveType: '4g' });
    vi.stubGlobal('navigator', { connection });

    const { result } = renderHook(() => useReducedData());
    expect(result.current).toBe(false);

    act(() => {
      connection.saveData = true;
      connection.dispatchEvent(new Event('change'));
    });
    expect(result.current).toBe(true);

    act(() => {
      connection.saveData = false;
      connection.dispatchEvent(new Event('change'));
    });
    expect(result.current).toBe(false);
  });
});
