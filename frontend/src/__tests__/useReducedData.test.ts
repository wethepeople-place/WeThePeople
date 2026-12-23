import { describe, expect, it } from 'vitest';

import { prefersReducedData } from '../hooks/useReducedData';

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
