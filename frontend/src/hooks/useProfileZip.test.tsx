import { act, renderHook } from '@testing-library/react';
import { beforeEach, describe, expect, it } from 'vitest';

import { setStoredProfileZip, useProfileZip } from './useProfileZip';

describe('useProfileZip', () => {
  beforeEach(() => localStorage.clear());

  it('reads the saved ZIP and updates consumers after a profile save', () => {
    localStorage.setItem('wtp_profile_zip', '21136');
    const { result } = renderHook(() => useProfileZip());

    expect(result.current).toBe('21136');

    act(() => setStoredProfileZip('21208'));
    expect(result.current).toBe('21208');
  });

  it('rejects incomplete or malformed postal values', () => {
    const { result } = renderHook(() => useProfileZip());

    act(() => setStoredProfileZip('21-13'));
    expect(result.current).toBe('');
    expect(localStorage.getItem('wtp_profile_zip')).toBeNull();
  });
});
